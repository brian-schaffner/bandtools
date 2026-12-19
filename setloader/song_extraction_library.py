#!/usr/local/bin/python3
"""
Reusable library for extracting songs from validated titles and creating SBP files.
"""

import json
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
from sbp_library import SBPLibrary, SBPFile, Song, Set, SetItem, calculate_key_offset
from sbp_naming import format_sbp_set_name, truncate_name
from datetime import datetime

# Song Book Pro blanks every SyncId when it imports a .sbp share, so each import adds new
# sets. A .sbpbackup import keeps SyncIds and updates the set or item that already has
# that SyncId, which makes re-importing a gig idempotent.
OUTPUT_SUFFIX = ".sbpbackup"

SYNC_NAMESPACE = uuid.UUID("6f1d2c4e-7a51-4c1b-9f0e-2b7d8c3a5e10")

# Hidden (Deleted) items for the slots after a set's last song, so re-importing a gig
# whose set got shorter hides the songs left over from the longer version.
TRAILING_TOMBSTONE_SLOTS = 15


def stable_sync_id(*parts: Any) -> str:
    return str(uuid.uuid5(SYNC_NAMESPACE, "|".join(str(p) for p in parts)))

class SongExtractionError(Exception):
    """Custom exception for song extraction errors."""
    pass

class SongExtractor:
    """
    A reusable library for extracting songs from validated titles and creating SBP files.
    """
    
    def __init__(self, user_id: str, backup_path: Path):
        """
        Initialize the song extractor.
        
        Args:
            user_id: User's email address/account ID
            backup_path: Path to user's SBP backup file
        """
        self.user_id = user_id
        self.backup_path = backup_path
        self.sbp_lib = SBPLibrary()
        self.backup_sbp = None
        
        # Load SBP backup
        self._load_backup()
    
    def _load_backup(self):
        """Load the user's SBP backup file."""
        try:
            self.backup_sbp = self.sbp_lib.load_sbp_file(self.backup_path)
            print(f"Loaded backup with {len(self.backup_sbp.songs)} songs")
        except Exception as e:
            raise SongExtractionError(f"Error loading SBP backup {self.backup_path}: {e}")
    
    def _find_song_by_id(self, song_id: int) -> Optional[Song]:
        """
        Find a song in the backup by ID.
        
        Args:
            song_id: Song ID to search for
            
        Returns:
            Song object if found, None otherwise
        """
        for song in self.backup_sbp.songs:
            if song.id == song_id:
                return song
        return None
    
    def _find_song_by_title(self, title: str) -> Optional[Song]:
        """
        Find a song in the backup by title (case-insensitive).
        
        Args:
            title: Song title to search for
            
        Returns:
            Song object if found, None otherwise
        """
        normalized_title = self._normalize_title(title)
        
        for song in self.backup_sbp.songs:
            if self._normalize_title(song.name) == normalized_title:
                return song
        return None
    
    def _normalize_title(self, title: str) -> str:
        """
        Normalize a song title for comparison.
        
        Args:
            title: Original title
            
        Returns:
            Normalized title
        """
        if not title:
            return ""
        
        # Convert to lowercase and strip whitespace
        normalized = title.lower().strip()
        
        # Remove common punctuation and extra spaces
        import re
        normalized = re.sub(r'[^\w\s]', '', normalized)
        normalized = re.sub(r'\s+', ' ', normalized)
        
        return normalized
    
    def extract_songs_from_set(self, set_data: Dict[str, Any]) -> Tuple[List[Tuple[Song, Optional[str]]], List[str]]:
        """
        Extract songs from a validated set.
        
        Args:
            set_data: Set data with validated songs
            
        Returns:
            Tuple of (extracted_songs_with_keys, missing_titles)
            where extracted_songs_with_keys is a list of (Song, setlist_key) tuples
        """
        extracted_songs = []
        missing_titles = []
        
        for song_data in set_data.get('songs', []):
            if not song_data.get('validated', False):
                missing_titles.append(song_data.get('title', 'Unknown'))
                continue
            
            # Get the key from the setlist (if specified)
            setlist_key = song_data.get('key')
            
            song_id = song_data.get('song_id')
            if song_id:
                # Try to find by ID first (most reliable)
                song = self._find_song_by_id(song_id)
                if song:
                    extracted_songs.append((song, setlist_key))
                    continue
            
            # Fallback to mapped catalog title, then original PDF title
            title = song_data.get('validated_title') or song_data.get('title', '')
            if title:
                song = self._find_song_by_title(title)
                if song:
                    extracted_songs.append((song, setlist_key))
                else:
                    missing_titles.append(title)
        
        return extracted_songs, missing_titles
    
    def extract_songs_from_extras(self, extras: List[Dict[str, Any]]) -> Tuple[List[Tuple[Song, Optional[str]]], List[str]]:
        """
        Extract songs from validated extras.
        
        Args:
            extras: List of extra song data
            
        Returns:
            Tuple of (extracted_songs_with_keys, missing_titles)
            where extracted_songs_with_keys is a list of (Song, setlist_key) tuples
        """
        extracted_songs = []
        missing_titles = []
        
        for song_data in extras:
            if not song_data.get('validated', False):
                missing_titles.append(song_data.get('title', 'Unknown'))
                continue
            
            # Get the key from the setlist (if specified)
            setlist_key = song_data.get('key')
            
            song_id = song_data.get('song_id')
            if song_id:
                # Try to find by ID first (most reliable)
                song = self._find_song_by_id(song_id)
                if song:
                    extracted_songs.append((song, setlist_key))
                    continue
            
            # Fallback to mapped catalog title, then original PDF title
            title = song_data.get('validated_title') or song_data.get('title', '')
            if title:
                song = self._find_song_by_title(title)
                if song:
                    extracted_songs.append((song, setlist_key))
                else:
                    missing_titles.append(title)
        
        return extracted_songs, missing_titles
    
    def create_sbp_file(self, validated_data: Dict[str, Any], set_name: str = "Extracted Set") -> SBPFile:
        """
        Create a new SBP file from validated data.
        
        Args:
            validated_data: Validated song data
            set_name: Name for the new set
            
        Returns:
            New SBP file with extracted songs
        """
        # Collect all unique songs that will be used in sets
        used_songs = set()
        
        # Process each set to collect used songs
        for set_data in validated_data.get('sets', []):
            set_songs_with_keys, _ = self.extract_songs_from_set(set_data)
            for song, _ in set_songs_with_keys:
                used_songs.add(song.id)
        
        # Process extras to collect used songs
        for extra_data in validated_data.get('extras', []):
            if extra_data.get('validated', False):
                song_id = extra_data.get('song_id')
                if song_id:
                    used_songs.add(song_id)
        
        # A backup import overwrites any library song with the same SyncId, which would undo
        # edits made on the device since the backup was uploaded. Without one, Song Book Pro
        # reuses the library song with the same name and content.
        used_songs_list = [
            replace(song, sync_id="") for song in self.backup_sbp.songs if song.id in used_songs
        ]
        
        new_sbp = SBPFile(
            version="1.0",
            songs=used_songs_list,  # Only include songs that are actually used
            sets=[],
            folders=[]  # Don't carry over folders from backup - avoids duplicate set issues on import
        )
        
        pdf_sets = validated_data.get('sets', [])
        has_extras = bool(validated_data.get('extras'))
        total_pdf_sets = len(pdf_sets)

        # Song Book Pro keys set items by Id across the whole file (like its own
        # database), so item Ids must not restart per set.
        next_item_id = 1

        def add_set(label: str, songs_with_keys: List[Tuple[Song, Optional[str]]]) -> None:
            nonlocal next_item_id
            set_id = len(new_sbp.sets) + 1
            full_name = format_sbp_set_name(
                set_name,
                label,
                total_pdf_sets=total_pdf_sets,
                has_extras=has_extras,
            )
            set_sync = stable_sync_id(self.user_id, full_name)
            set_obj = self.sbp_lib.create_set(
                name=full_name,
                songs=[],
                id=set_id,
                sync_id=set_sync,
            )
            modified = datetime.now().isoformat() + 'Z'

            def add_item(order: int, song: Song, key_offset: int, deleted: bool) -> None:
                nonlocal next_item_id
                # Keyed by slot, so a regenerated gig replaces each position in place.
                set_obj.items.append(SetItem(
                    id=next_item_id,
                    order=order,
                    capo=0,
                    set_id=set_id,
                    song_id=song.id,
                    key_offset=key_offset,
                    modified_datetime=modified,
                    deleted=deleted,
                    sync_id=stable_sync_id(set_sync, order),
                    notes_text=None,
                    section_order="",
                    item_type=1,
                    content=""
                ))
                next_item_id += 1

            for order, (song, setlist_key) in enumerate(songs_with_keys):
                key_offset = 0
                if setlist_key:
                    key_offset = calculate_key_offset(
                        setlist_key,
                        song.key,
                        song.key_shift
                    )
                add_item(order, song, key_offset, deleted=False)

            # Song Book Pro drops items whose song isn't in the file, so tombstones point at
            # a song this set already uses.
            first_song = songs_with_keys[0][0]
            for order in range(len(songs_with_keys), len(songs_with_keys) + TRAILING_TOMBSTONE_SLOTS):
                add_item(order, first_song, 0, deleted=True)

            new_sbp.sets.append(set_obj)

        for set_data in pdf_sets:
            set_songs_with_keys, _ = self.extract_songs_from_set(set_data)
            if set_songs_with_keys:
                add_set(set_data.get('name', 'Set'), set_songs_with_keys)

        extras = validated_data.get('extras', [])
        if extras:
            extra_songs_with_keys, _ = self.extract_songs_from_extras(extras)
            if extra_songs_with_keys:
                add_set("Extras", extra_songs_with_keys)

        return new_sbp
    
    def extract_and_save(self, input_data: Dict[str, Any], output_path: Path, set_name: str = "Extracted Set") -> Dict[str, Any]:
        """
        Extract songs and save to SBP file.
        
        Args:
            input_data: Validated song data
            output_path: Path to save the SBP file
            set_name: Name for the new set
            
        Returns:
            Dictionary with extraction results and statistics
        """
        try:
            # Create SBP file
            new_sbp = self.create_sbp_file(input_data, set_name)
            
            # Save SBP file
            self.sbp_lib.save_sbp_file(new_sbp, output_path)
            
            # Calculate statistics
            total_songs = 0
            extracted_songs = 0
            missing_songs = 0
            
            # Count songs in sets
            for set_data in input_data.get('sets', []):
                songs = set_data.get('songs', [])
                total_songs += len(songs)
                for song in songs:
                    if song.get('validated', False):
                        extracted_songs += 1
                    else:
                        missing_songs += 1
            
            # Count extras
            extras = input_data.get('extras', [])
            total_songs += len(extras)
            for song in extras:
                if song.get('validated', False):
                    extracted_songs += 1
                else:
                    missing_songs += 1
            
            # Get file size
            file_size = output_path.stat().st_size if output_path.exists() else 0
            
            return {
                'success': True,
                'output_path': str(output_path),
                'file_size': file_size,
                'statistics': {
                    'total_songs': total_songs,
                    'extracted_songs': extracted_songs,
                    'missing_songs': missing_songs,
                    'sets_created': len(new_sbp.sets),
                    'songs_in_backup': len(self.backup_sbp.songs)
                },
                'sets': [
                    {
                        'name': set_obj.name,
                        'song_count': sum(1 for item in set_obj.items if not item.deleted)
                    }
                    for set_obj in new_sbp.sets
                ]
            }
            
        except Exception as e:
            raise SongExtractionError(f"Error creating SBP file: {e}")
    
    def get_summary(self, result: Dict[str, Any]) -> str:
        """
        Get a summary of the extraction results.
        
        Args:
            result: Extraction result dictionary
            
        Returns:
            Summary string
        """
        if not result.get('success', False):
            return "Extraction failed"
        
        stats = result['statistics']
        summary_parts = []
        
        summary_parts.append(f"✅ SBP file created: {result['output_path']}")
        summary_parts.append(f"📊 File size: {result['file_size']:,} bytes")
        summary_parts.append(f"🎵 Total songs: {stats['total_songs']}")
        summary_parts.append(f"✅ Extracted: {stats['extracted_songs']}")
        summary_parts.append(f"❌ Missing: {stats['missing_songs']}")
        summary_parts.append(f"📁 Sets created: {stats['sets_created']}")
        
        if result.get('sets'):
            summary_parts.append("\nSets created:")
            for set_info in result['sets']:
                summary_parts.append(f"  - {set_info['name']}: {set_info['song_count']} songs")
        
        return "\n".join(summary_parts)

# Convenience function for simple usage
def extract_songs_from_json(input_data: Dict[str, Any], user_id: str, backup_path: Path, output_path: Path, set_name: str = "Extracted Set") -> Dict[str, Any]:
    """
    Convenience function to extract songs from JSON data.
    
    Args:
        input_data: Validated song data
        user_id: User's email address/account ID
        backup_path: Path to user's SBP backup file
        output_path: Path to save the SBP file
        set_name: Name for the new set
        
    Returns:
        Dictionary with extraction results
        
    Raises:
        SongExtractionError: If extraction fails
    """
    extractor = SongExtractor(user_id, backup_path)
    return extractor.extract_and_save(input_data, output_path, set_name)