import chromadb
from chromadb.config import Settings
from typing import List, Dict, Any, Optional
import os
from app.core.config import settings
import json
import re

class VectorService:
    def __init__(self):
        try:
            self.client = chromadb.PersistentClient(
                path=settings.chroma_persist_directory
            )
            
            self.collection = self.client.get_or_create_collection(
                name="stem_transcripts",
                metadata={"hnsw:space": "cosine"}
            )
            
            # Separate collection for video clips (title + description + transcript segment)
            self.clip_collection = self.client.get_or_create_collection(
                name="video_clips",
                metadata={"hnsw:space": "cosine"}
            )
            
        except Exception as e:
            print(f"Error initializing VectorService: {e}")
            raise
    
    def clean_transcript(self, transcript: str) -> str:
        """
        Clean transcript by removing noise and normalizing whitespace.
        
        Steps:
        1. Remove tags like [Music], [Applause], [Laughter], etc.
        2. Normalize whitespace (collapse multiple spaces/tabs, trim)
        3. Preserve paragraph structure if needed
        """
        if not transcript:
            return ""
        
        # Remove noise tags like [Music], [Applause], [Laughter], etc.
        # Match patterns like [Music], [Applause], [Laughter], [Instructor], etc.
        transcript = re.sub(r'\[[^\]]+\]', '', transcript)
        
        # Remove leading/trailing dashes and spaces that might be left
        transcript = re.sub(r'^-\s*', '', transcript, flags=re.MULTILINE)
        
        # Normalize whitespace: collapse multiple spaces/tabs into single space
        transcript = re.sub(r'[ \t]+', ' ', transcript)
        
        # Normalize newlines: collapse multiple newlines, but preserve paragraph breaks
        transcript = re.sub(r'\n\s*\n\s*\n+', '\n\n', transcript)
        
        # Trim whitespace from start and end
        transcript = transcript.strip()
        
        return transcript
    
    def _estimate_tokens(self, text: str) -> int:
        """
        Estimate token count from text.
        Rough approximation: 1 token ≈ 4 characters (conservative estimate)
        This is used for chunk sizing (target: 350-600 tokens)
        """
        # Simple character-based estimation (1 token ≈ 4 chars)
        # This is a conservative estimate; actual tokens may vary
        return len(text) // 4
    
    def _split_sentences(self, text: str) -> List[str]:
        """
        Split text into sentences using regex.
        Handles common sentence endings: . ! ? followed by space or end of text
        """
        # Pattern to match sentence endings
        # Match: . ! ? followed by space/newline or end of string
        # Avoid splitting on abbreviations like "Mr.", "Dr.", "etc." (common ones)
        # This is a simple approach - for production, consider using nltk or spaCy
        sentence_pattern = r'(?<=[.!?])\s+(?=[A-Z0-9])|(?<=[.!?])\s*$'
        sentences = re.split(sentence_pattern, text)
        
        # Filter out empty sentences and clean them
        sentences = [s.strip() for s in sentences if s.strip()]
        
        # If no sentences found (maybe no punctuation), return the whole text as one sentence
        if not sentences:
            return [text.strip()] if text.strip() else []
        
        return sentences
    
    def _create_sentence_aware_chunks(
        self, 
        text: str, 
        target_tokens_min: int = 350, 
        target_tokens_max: int = 600,
        overlap_percent: float = 0.15
    ) -> List[str]:
        """
        Create sentence-aware chunks with token-based sizing and overlap.
        
        Args:
            text: Cleaned transcript text
            target_tokens_min: Minimum tokens per chunk (default: 350)
            target_tokens_max: Maximum tokens per chunk (default: 600)
            overlap_percent: Overlap percentage between chunks (default: 15% = 0.15)
        
        Returns:
            List of text chunks
        """
        # Convert token targets to character targets (rough estimate)
        # 350 tokens ≈ 1400 chars, 600 tokens ≈ 2400 chars
        min_chars = target_tokens_min * 4
        max_chars = target_tokens_max * 4
        
        # Split into sentences
        sentences = self._split_sentences(text)
        
        if not sentences:
            return [text] if text else []
        
        chunks = []
        current_chunk = []
        current_length = 0
        
        for i, sentence in enumerate(sentences):
            sentence_length = len(sentence)
            
            # Check if adding this sentence would exceed max
            would_exceed_max = (current_length + sentence_length) > max_chars
            
            if would_exceed_max and current_chunk:
                # Current chunk would exceed max, so finalize it first
                chunk_text = ' '.join(current_chunk)
                token_count = self._estimate_tokens(chunk_text)
                
                if token_count >= target_tokens_min:
                    # Chunk meets minimum size, add it
                    chunks.append(chunk_text)
                    
                    # Calculate overlap: keep last N sentences for overlap
                    overlap_sentences = max(1, int(len(current_chunk) * overlap_percent))
                    current_chunk = current_chunk[-overlap_sentences:]
                    current_length = sum(len(s) + 1 for s in current_chunk)  # +1 for each space
                # If chunk is too small, we'll continue adding (even if it exceeds max slightly)
            
            # Add current sentence to chunk
            current_chunk.append(sentence)
            current_length += sentence_length + 1  # +1 for space between sentences
        
        # Add remaining chunk if it exists
        if current_chunk:
            chunk_text = ' '.join(current_chunk)
            # Add even if slightly below min (to avoid losing content)
            if self._estimate_tokens(chunk_text) >= target_tokens_min * 0.7:  # Allow 70% of min
                chunks.append(chunk_text)
            elif chunks:
                # Merge with last chunk if too small
                chunks[-1] += ' ' + chunk_text
            else:
                # If it's the only chunk, add it anyway
                chunks.append(chunk_text)
        
        return chunks
    
    def add_transcript(
        self, 
        video_id: str, 
        transcript: str, 
        topic: str, 
        title: str,
        include_header: bool = True
    ):
        """
        Add transcript to vector database with cleaning and sentence-aware chunking.
        
        Args:
            video_id: Video identifier
            transcript: Raw transcript text
            topic: Topic category
            title: Video title
            include_header: Whether to include "{title} — {topic}" header in chunks
        """
        if not transcript or not transcript.strip():
            return
        
        # Step 1: Clean transcript
        cleaned_transcript = self.clean_transcript(transcript)
        
        if not cleaned_transcript:
            return
        
        # Step 2: Create sentence-aware chunks (350-600 tokens with 15% overlap)
        chunks = self._create_sentence_aware_chunks(
            cleaned_transcript,
            target_tokens_min=350,
            target_tokens_max=600,
            overlap_percent=0.15  # 15% overlap (within 10-20% range)
        )
        
        if not chunks:
            return
        
        # Step 3: Prepare documents with optional header
        documents = []
        metadatas = []
        ids = []
        
        header = f"{title} — {topic}" if include_header else ""
        
        for i, chunk in enumerate(chunks):
            # Optionally prepend header to chunk
            if include_header and header:
                document_text = f"{header}\n\n{chunk}"
            else:
                document_text = chunk
            
            doc_id = f"{video_id}_chunk_{i}"
            documents.append(document_text)
            
            metadatas.append({
                "video_id": video_id,
                "topic": topic,
                "title": title,
                "chunk_index": i,
                "token_estimate": self._estimate_tokens(chunk)
            })
            ids.append(doc_id)
        
        # Step 4: Add to ChromaDB collection
        if documents and metadatas and ids:
            try:
                self.collection.add(
                    documents=documents,
                    metadatas=metadatas,
                    ids=ids
                )
            except Exception as e:
                print(f"Error adding transcript chunks for video {video_id}: {e}")
                raise
    
    def search_similar(self, query: str, n_results: int = 5) -> List[Dict[str, Any]]:
        """Search for similar content in the vector database using semantic similarity"""
        try:
            count = self.collection.count()
            if count == 0:
                print(f"🔍 Vector database is empty (0 documents)")
                return []
            
            print(f"🔍 Searching for '{query}' in {count} documents using semantic similarity")
            
            # Use semantic search to find the most relevant content
            results = self.collection.query(
                query_texts=[query],
                n_results=min(n_results, count),  # Don't ask for more results than available
                include=['documents', 'metadatas', 'distances']
            )
            
            # Format results
            formatted_results = []
            if results and 'documents' in results and results['documents']:
                for i in range(len(results['documents'][0])):
                    formatted_results.append({
                        'content': results['documents'][0][i],
                        'metadata': results['metadatas'][0][i] if 'metadatas' in results and results['metadatas'] else {},
                        'distance': results['distances'][0][i] if 'distances' in results and results['distances'] else None
                    })
                
                print(f"  📊 Found {len(formatted_results)} semantically relevant results")
                # Log similarity scores for debugging
                if formatted_results:
                    for i, result in enumerate(formatted_results[:3]):
                        distance = result.get('distance', 'unknown')
                        title = result['metadata'].get('title', 'Unknown')
                        print(f"  📋 Result {i+1}: {title} (similarity: {distance})")
            
            return formatted_results
            
        except Exception as e:
            print(f"Error in search_similar: {e}")
            import traceback
            traceback.print_exc()
            return []
    
    def get_context_for_query(self, query: str, topic: str = None) -> str:
        """Get relevant context for a query based on semantic similarity"""
        try:
            # Always search for semantically similar content regardless of topic
            # The vector database will return the most relevant chunks based on content similarity
            results = self.search_similar(query, n_results=5)
            
            if not results:
                print(f"🔍 No search results found for query: '{query}'")
                return ""
            
            context = ""
            print(f"🎯 Vector context: Found {len(results)} relevant chunks based on semantic similarity")
            
            # Take the top 3 most relevant chunks (they're already ranked by similarity)
            for i, result in enumerate(results[:3]):
                content = result['content']
                metadata = result['metadata']
                distance = result.get('distance', 'unknown')
                
                # Add content with metadata info for context
                context += f"[From: {metadata.get('title', 'Unknown')} - {metadata.get('topic', 'Unknown topic')}]\n{content}\n\n"
                
                print(f"  📹 Chunk {i+1}: {metadata.get('title', 'Unknown')} (similarity: {distance})")
            
            final_context = context.strip()
            return final_context
            
        except Exception as e:
            print(f"Error in vector service: {e}")
            import traceback
            traceback.print_exc()
            return ""
    


    def _split_text(self, text: str, chunk_size: int = 1000, overlap: int = 200) -> List[str]:
        """
        Legacy method: Split text into overlapping chunks (character-based).
        DEPRECATED: Use _create_sentence_aware_chunks instead for better quality.
        """
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + chunk_size
            chunk = text[start:end]
            chunks.append(chunk)
            start = end - overlap
        
        return chunks
    
    def delete_video_transcripts(self, video_id: str):
        """Delete all chunks for a specific video"""
        # Get all documents for this video
        results = self.collection.get(
            where={"video_id": video_id}
        )
        
        if results['ids']:
            self.collection.delete(ids=results['ids'])
    
    def get_collection_stats(self) -> Dict[str, Any]:
        """Get statistics about the collection"""
        try:
            count = self.collection.count()
            
            if count > 0:
                # Get a sample document to see the structure
                sample = self.collection.get(limit=1)
                if sample and sample['documents']:
                    return {
                        "count": count,
                        "sample_length": len(sample['documents'][0]),
                        "sample_metadata": sample['metadatas'][0] if 'metadatas' in sample else {}
                    }
            
            return {"count": count}
            
        except Exception as e:
            print(f"Error getting collection stats: {e}")
            return {"error": str(e)}
    
    def check_database_health(self) -> bool:
        """Check if the vector database is healthy and has data"""
        try:
            count = self.collection.count()
            return count > 0
        except Exception as e:
            print(f"Vector database health check failed: {e}")
            return False
    
    def load_and_process_metadata_file(
        self, 
        metadata_file: str = "video_metadata_complete.json",
        clear_existing: bool = True,
        include_header: bool = True
    ) -> Dict[str, Any]:
        """
        Load video metadata from JSON file and process all transcripts into ChromaDB.
        
        Args:
            metadata_file: Path to video_metadata_complete.json
            clear_existing: Whether to clear existing ChromaDB data before processing
            include_header: Whether to include "{title} — {topic}" header in chunks
        
        Returns:
            Dictionary with processing statistics
        """
        if not os.path.exists(metadata_file):
            raise FileNotFoundError(f"Metadata file not found: {metadata_file}")
        
        # Load metadata
        with open(metadata_file, 'r', encoding='utf-8') as f:
            videos = json.load(f)
        
        # Clear existing data if requested
        if clear_existing:
            print("🧹 Clearing existing ChromaDB data...")
            try:
                count = self.collection.count()
                if count > 0:
                    self.collection.delete(where={})
                    print(f"✅ Deleted {count} existing embeddings")
            except Exception as e:
                print(f"⚠️  Error clearing existing data: {e}")
        
        # Process each video
        stats = {
            "total_videos": len(videos),
            "processed": 0,
            "skipped": 0,
            "failed": 0,
            "total_chunks": 0,
            "errors": []
        }
        
        print(f"\n🔄 Processing {len(videos)} videos from {metadata_file}...")
        print("=" * 60)
        
        for i, video in enumerate(videos, 1):
            video_id = video.get('video_id', '')
            title = video.get('title', 'Untitled')
            topic = video.get('topic', 'General')
            normalized_topic = video.get('normalized_topic', '')
            transcript = video.get('transcript', '')
            
            # Use normalized_topic if available
            if not normalized_topic:
                # Try normalized_topics (plural, array)
                normalized_topics = video.get('normalized_topics', [])
                if normalized_topics and isinstance(normalized_topics, list) and len(normalized_topics) > 0:
                    normalized_topic = normalized_topics[0]
                else:
                    normalized_topic = topic.lower()
            
            if not video_id:
                print(f"  ⚠️  [{i}/{len(videos)}] Skipping: Missing video_id")
                stats["skipped"] += 1
                continue
            
            if not transcript or not transcript.strip():
                print(f"  ⚠️  [{i}/{len(videos)}] Skipping {title}: No transcript")
                stats["skipped"] += 1
                continue
            
            try:
                print(f"  📹 [{i}/{len(videos)}] Processing: {title}")
                
                # Add transcript with cleaning and chunking
                self.add_transcript(
                    video_id=video_id,
                    transcript=transcript,
                    topic=normalized_topic,
                    title=title,
                    include_header=include_header
                )
                
                # Count chunks added (estimate)
                cleaned = self.clean_transcript(transcript)
                chunks = self._create_sentence_aware_chunks(cleaned)
                stats["total_chunks"] += len(chunks)
                stats["processed"] += 1
                
                print(f"     ✅ Added {len(chunks)} chunks")
                
            except Exception as e:
                print(f"     ❌ Error: {e}")
                stats["failed"] += 1
                stats["errors"].append({
                    "video_id": video_id,
                    "title": title,
                    "error": str(e)
                })
        
        # Final statistics
        final_count = self.collection.count()
        stats["final_chromadb_count"] = final_count
        
        print("\n" + "=" * 60)
        print("🎉 PROCESSING COMPLETE!")
        print("=" * 60)
        print(f"✅ Processed: {stats['processed']} videos")
        print(f"⚠️  Skipped: {stats['skipped']} videos")
        print(f"❌ Failed: {stats['failed']} videos")
        print(f"📊 Total chunks created: {stats['total_chunks']}")
        print(f"🗄️  Final ChromaDB count: {stats['final_chromadb_count']}")
        
        return stats 
    
    # ==================== CLIP-LEVEL METHODS ====================
    
    def _extract_transcript_segment(
        self, 
        full_transcript: str, 
        start_time: int, 
        end_time: int,
        video_duration: Optional[int] = None
    ) -> str:
        """
        Extract transcript segment corresponding to clip's time range.
        
        Args:
            full_transcript: Full video transcript text
            start_time: Clip start time in seconds
            end_time: Clip end time in seconds
            video_duration: Video duration in seconds (optional, will estimate if not provided)
        
        Returns:
            Extracted transcript segment text
        """
        if not full_transcript or not full_transcript.strip():
            return ""
        
        # Clean transcript
        cleaned_transcript = self.clean_transcript(full_transcript)
        if not cleaned_transcript:
            return ""
        
        # Extract transcript segment based on proportional position
        # Since we don't have exact word-level timestamps, we'll estimate based on:
        # 1. If video_duration is provided, use it
        # 2. Otherwise, estimate from word count (average ~2.5 words/second)
        words = cleaned_transcript.split()
        word_count = len(words)
        
        if word_count == 0:
            return ""
        
        # Estimate video duration
        if video_duration and video_duration > 0:
            estimated_duration = video_duration
        else:
            # Estimate duration from word count (average speaking rate: ~150 words/min = 2.5 words/sec)
            words_per_second = 2.5
            estimated_duration = max(1, int(word_count / words_per_second))
        
        if estimated_duration <= 0:
            # Fallback: use a default duration based on word count
            estimated_duration = max(10, word_count // 3)  # Conservative estimate
        
        # Calculate proportional positions in transcript (as ratios 0-1)
        # Clamp to valid range
        clip_duration = end_time - start_time
        if clip_duration <= 0:
            clip_duration = 10  # Default clip duration if invalid
        
        # Calculate ratios (where in the video this clip appears)
        start_ratio = max(0.0, min(1.0, start_time / max(1, estimated_duration)))
        end_ratio = max(0.0, min(1.0, end_time / max(1, estimated_duration)))
        
        # Ensure end_ratio is after start_ratio
        if end_ratio <= start_ratio:
            # If clip spans beyond estimated duration, extract a proportional segment
            clip_duration_ratio = clip_duration / max(1, estimated_duration)
            end_ratio = min(1.0, start_ratio + clip_duration_ratio)
        
        # Calculate word positions based on ratios
        start_word_index = int(start_ratio * word_count)
        end_word_index = int(end_ratio * word_count)
        
        # Ensure valid range and minimum segment size
        start_word_index = max(0, min(start_word_index, word_count - 1))
        end_word_index = max(start_word_index + 10, min(end_word_index, word_count))  # At least 10 words
        
        # Extract words for this segment
        segment_words = words[start_word_index:end_word_index]
        segment_text = ' '.join(segment_words)
        
        return segment_text.strip()
    
    def add_clip(
        self,
        video_id: str,
        clip_id: str,
        title: str,
        description: str,
        start_time: int,
        end_time: int,
        topic: str,
        video_title: str,
        transcript_segment: str = ""
    ):
        """
        Add a single clip to the clip collection.
        Uses title + description + transcript segment for embedding.
        
        Args:
            video_id: Video identifier
            clip_id: Clip identifier
            title: Clip title
            description: Clip description
            start_time: Start time in seconds
            end_time: End time in seconds
            topic: Topic category
            video_title: Full video title
            transcript_segment: Transcript text for this clip's time range
        """
        # Create document text from clip title + description + transcript segment
        if transcript_segment and transcript_segment.strip():
            document_text = f"{title}\n{description}\n\n{transcript_segment}".strip()
        else:
            # Fallback to title + description only if no transcript segment
            document_text = f"{title}\n{description}".strip()
        
        if not document_text:
            print(f"⚠️ Warning: Empty clip text for {video_id}/{clip_id}, skipping")
            return
        
        clip_doc_id = f"{video_id}_{clip_id}"
        
        metadata = {
            "video_id": video_id,
            "clip_id": clip_id,
            "title": title,
            "description": description,
            "start_time": start_time,
            "end_time": end_time,
            "topic": topic,
            "video_title": video_title
        }
        
        try:
            self.clip_collection.add(
                documents=[document_text],
                metadatas=[metadata],
                ids=[clip_doc_id]
            )
        except Exception as e:
            print(f"Error adding clip {clip_doc_id}: {e}")
            raise
    
    def load_clips_from_metadata_file(
        self,
        metadata_file: str = "video_metadata_complete.json",
        clear_existing: bool = True
    ) -> Dict[str, Any]:
        """
        Load video clips from JSON file and store them in ChromaDB.
        Uses clip title + description for embeddings.
        
        Args:
            metadata_file: Path to video_metadata_complete.json
            clear_existing: Whether to clear existing clip data before processing
            
        Returns:
            Dictionary with processing statistics
        """
        if not os.path.exists(metadata_file):
            raise FileNotFoundError(f"Metadata file not found: {metadata_file}")
        
        # Load metadata
        with open(metadata_file, 'r', encoding='utf-8') as f:
            videos = json.load(f)
        
        # Clear existing clips if requested
        if clear_existing:
            print("🧹 Clearing existing clip embeddings...")
            try:
                count = self.clip_collection.count()
                if count > 0:
                    # Get all IDs and delete them (ChromaDB requires explicit IDs for delete)
                    all_ids = self.clip_collection.get()['ids']
                    if all_ids:
                        self.clip_collection.delete(ids=all_ids)
                        print(f"✅ Deleted {count} existing clip embeddings")
            except Exception as e:
                print(f"⚠️  Error clearing existing clip data: {e}")
        
        # Process each video's clips
        stats = {
            "total_videos": len(videos),
            "processed_videos": 0,
            "total_clips": 0,
            "skipped_clips": 0,
            "failed_clips": 0,
            "errors": []
        }
        
        print(f"\n🔄 Processing clips from {len(videos)} videos...")
        print("=" * 60)
        
        for i, video in enumerate(videos, 1):
            video_id = video.get('video_id', '')
            video_title = video.get('title', 'Untitled')
            topic = video.get('normalized_topic', video.get('topic', 'General'))
            clips = video.get('clips', [])
            full_transcript = video.get('transcript', '')
            video_duration = video.get('duration', 0)
            
            if not video_id:
                print(f"  ⚠️  [{i}/{len(videos)}] Skipping: Missing video_id")
                continue
            
            if not clips:
                print(f"  ⚠️  [{i}/{len(videos)}] {video_title}: No clips defined")
                continue
            
            print(f"  📹 [{i}/{len(videos)}] Processing: {video_title} ({len(clips)} clips)")
            
            for clip in clips:
                try:
                    clip_id = clip.get('clip_id', '')
                    title = clip.get('title', '')
                    description = clip.get('description', '')
                    start_time = clip.get('start_time', 0)
                    end_time = clip.get('end_time', 0)
                    
                    if not clip_id or not title:
                        stats["skipped_clips"] += 1
                        continue
                    
                    # Extract transcript segment for this clip's time range
                    transcript_segment = ""
                    if full_transcript and full_transcript.strip() and start_time >= 0 and end_time > start_time:
                        try:
                            transcript_segment = self._extract_transcript_segment(
                                full_transcript=full_transcript,
                                start_time=start_time,
                                end_time=end_time,
                                video_duration=video_duration if video_duration > 0 else None
                            )
                        except Exception as e:
                            print(f"     ⚠️  Could not extract transcript segment for {clip_id}: {e}")
                            # Continue with title + description only
                            transcript_segment = ""
                    
                    # Add clip to collection with transcript segment
                    self.add_clip(
                        video_id=video_id,
                        clip_id=clip_id,
                        title=title,
                        description=description,
                        start_time=start_time,
                        end_time=end_time,
                        topic=topic,
                        video_title=video_title,
                        transcript_segment=transcript_segment
                    )
                    
                    stats["total_clips"] += 1
                    
                except Exception as e:
                    print(f"     ❌ Error processing clip {clip.get('clip_id', 'unknown')}: {e}")
                    stats["failed_clips"] += 1
                    stats["errors"].append({
                        "video_id": video_id,
                        "clip_id": clip.get('clip_id', 'unknown'),
                        "error": str(e)
                    })
            
            stats["processed_videos"] += 1
        
        # Final statistics
        final_count = self.clip_collection.count()
        stats["final_clip_count"] = final_count
        
        print("\n" + "=" * 60)
        print("🎉 CLIP PROCESSING COMPLETE!")
        print("=" * 60)
        print(f"✅ Processed: {stats['processed_videos']} videos")
        print(f"📊 Total clips added: {stats['total_clips']}")
        print(f"⚠️  Skipped: {stats['skipped_clips']} clips")
        print(f"❌ Failed: {stats['failed_clips']} clips")
        print(f"🗄️  Final clip count in ChromaDB: {stats['final_clip_count']}")
        
        return stats
    
    def search_similar_clips(
        self,
        query: str,
        n_results: int = 10,
        similarity_threshold: float = 0.5
    ) -> List[Dict[str, Any]]:
        """
        Search for similar clips using semantic similarity.
        Returns clips with distance < similarity_threshold.
        
        Args:
            query: Search query
            n_results: Maximum number of results to return
            similarity_threshold: Maximum distance (0.0 = identical, 1.0 = completely different)
                                  Lower distance = higher similarity
            
        Returns:
            List of clip dictionaries with metadata and similarity scores
        """
        try:
            count = self.clip_collection.count()
            if count == 0:
                print(f"🔍 Clip collection is empty (0 clips)")
                return []
            
            print(f"🔍 Searching for similar clips: '{query}' (requesting top {n_results} results)")
            
            # Use semantic search to find similar clips
            results = self.clip_collection.query(
                query_texts=[query],
                n_results=min(n_results, count),
                include=['documents', 'metadatas', 'distances']
            )
            
            # Format results - return ALL results (no threshold filtering here)
            # Threshold will be applied on FINAL combined score in _find_best_clip
            formatted_results = []
            if results and 'documents' in results and results['documents']:
                for i in range(len(results['documents'][0])):
                    distance = results['distances'][0][i] if 'distances' in results and results['distances'] else None
                    metadata = results['metadatas'][0][i] if 'metadatas' in results and results['metadatas'] else {}
                    
                    # Convert distance to similarity score (1 - distance for readability)
                    # Include ALL results, regardless of distance/threshold
                    similarity_score = 1.0 - distance if distance is not None else 0.5
                    
                    formatted_results.append({
                        'metadata': metadata,
                        'distance': distance if distance is not None else 0.5,
                        'similarity': similarity_score,
                        'content': results['documents'][0][i]  # Title + description
                    })
                
                print(f"  📊 Found {len(formatted_results)} clips from semantic search")
                
                # Log top results for debugging
                if formatted_results:
                    for i, result in enumerate(formatted_results[:5]):
                        title = result['metadata'].get('title', 'Unknown')
                        similarity = result['similarity']
                        distance = result['distance']
                        print(f"  📋 Clip {i+1}: {title} (similarity: {similarity:.3f}, distance: {distance:.3f})")
            
            return formatted_results
            
        except Exception as e:
            print(f"Error in search_similar_clips: {e}")
            import traceback
            traceback.print_exc()
            return []
    
    def check_clip_collection_health(self) -> bool:
        """Check if the clip collection is healthy and has data"""
        try:
            count = self.clip_collection.count()
            return count > 0
        except Exception as e:
            print(f"Clip collection health check failed: {e}")
            return False