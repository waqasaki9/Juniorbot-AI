#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script to update ChromaDB with video clip embeddings (title + description only)
from video_metadata_complete.json
"""

import sys
import os

# Set UTF-8 encoding for Windows
if sys.platform == 'win32':
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')

# Add the current directory to Python path
sys.path.append('.')

try:
    from app.services.vector_service import VectorService
    print("[OK] Successfully imported VectorService")
except ImportError as e:
    print(f"[ERROR] Import error: {e}")
    print("Please make sure you're running this from the project root directory.")
    sys.exit(1)

def main():
    print("=" * 60)
    print("ChromaDB Clip Update Script")
    print("=" * 60)
    
    # Initialize vector service
    try:
        print("\n[INFO] Initializing ChromaDB vector service...")
        vector_service = VectorService()
        print("[OK] Vector service initialized successfully")
    except Exception as e:
        print(f"[ERROR] Failed to initialize vector service: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    
    # Check if metadata file exists (try current dir and script dir)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    metadata_file = "video_metadata_complete.json"
    
    # Try current directory first
    if not os.path.exists(metadata_file):
        # Try script directory
        metadata_file = os.path.join(script_dir, "video_metadata_complete.json")
        if not os.path.exists(metadata_file):
            print(f"[ERROR] Metadata file not found: video_metadata_complete.json")
            print(f"[INFO] Searched in: {os.getcwd()}")
            print(f"[INFO] Searched in: {script_dir}")
            sys.exit(1)
    
    print(f"[INFO] Using metadata file: {metadata_file}")
    
    # Process all clips
    try:
        stats = vector_service.load_clips_from_metadata_file(
            metadata_file=metadata_file,
            clear_existing=True  # Clear old clip embeddings
        )
        
        print("\n[SUCCESS] ChromaDB clips have been successfully updated!")
        print("[INFO] The clip collection is now ready for semantic search!")
        
        # Verify clip collection health
        is_healthy = vector_service.check_clip_collection_health()
        if is_healthy:
            print("[OK] Clip collection is healthy and ready to use")
        else:
            print("[WARNING] Clip collection health check failed")
        
        return stats
        
    except Exception as e:
        print(f"[ERROR] Error processing clips: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()

