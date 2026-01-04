import re
from typing import List, Dict, Any, Optional
from youtube_transcript_api import YouTubeTranscriptApi
from pytube import YouTube
import json
import os
from app.core.config import settings
from app.services.vector_service import VectorService

class YouTubeService:
    def __init__(self):
        self.transcript_cache = {}
        self.vector_service = VectorService()
    
    def extract_video_id(self, url: str) -> str:
        """Extract video ID from YouTube URL"""
        patterns = [
            r'(?:youtube\.com\/watch\?v=|youtu\.be\/|youtube\.com\/embed\/)([^&\n?#]+)',
            r'youtube\.com\/watch\?.*v=([^&\n?#]+)'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                return match.group(1)
        
        raise ValueError("Invalid YouTube URL")
    
    def get_video_info(self, video_id: str) -> Dict[str, Any]:
        """Get video information using pytube"""
        try:
            yt = YouTube(f"https://www.youtube.com/watch?v={video_id}")
            return {
                "title": yt.title,
                "duration": yt.length,
                "description": yt.description,
                "author": yt.author
            }
        except Exception as e:
            print(f"Error getting video info: {e}")
            return {}
    
    def get_transcript(self, video_id: str) -> str:
        """Get transcript from YouTube video"""
        try:
            # Try to get transcript
            transcript_list = YouTubeTranscriptApi.get_transcript(video_id)
            
            # Combine all transcript parts
            full_transcript = ""
            for part in transcript_list:
                full_transcript += part['text'] + " "
            
            return full_transcript.strip()
        except Exception as e:
            print(f"Error getting transcript: {e}")
            return ""
    
    def process_video(self, url: str) -> Dict[str, Any]:
        """Process YouTube video and extract all necessary information"""
        try:
            video_id = self.extract_video_id(url)
            video_info = self.get_video_info(video_id)
            transcript = self.get_transcript(video_id)
            
            return {
                "video_id": video_id,
                "title": video_info.get("title", ""),
                "duration": video_info.get("duration", 0),
                "transcript": transcript,
                "url": url
            }
        except Exception as e:
            raise Exception(f"Error processing video: {e}")
    
    def save_video_metadata(self, video_data: Dict[str, Any], topic: str) -> Dict[str, Any]:
        """Save video metadata to JSON file for manual clip management"""
        metadata = {
            "video_id": video_data["video_id"],
            "title": video_data["title"],
            "topic": topic,
            "duration": video_data["duration"],
            "url": video_data["url"],
            "transcript": video_data["transcript"],
            "clips": []  # Will be populated manually
        }
        
        # Save to metadata file
        metadata_file = f"video_metadata_{video_data['video_id']}.json"
        with open(metadata_file, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
        
        return metadata
    
    def load_video_metadata(self, video_id: str) -> Optional[Dict[str, Any]]:
        """Load video metadata from JSON file"""
        metadata_file = f"video_metadata_{video_id}.json"
        if os.path.exists(metadata_file):
            with open(metadata_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        return None
    
    def get_relevant_clips(
        self, 
        query: str, 
        topic: str,
        n_semantic_results: int = 10,
        similarity_threshold: float = 0.6  # Allow more results (0.6 = more permissive)
    ) -> List[Dict[str, Any]]:
        """
        Hybrid approach: Use semantic search first, then keyword matching.
        
        1. Semantic search: Find top N most similar clips using ChromaDB
        2. Keyword matching: Use existing keyword matching on top N clips
        3. Return: Best clip from keyword matching
        
        Args:
            query: User query
            topic: Topic category
            n_semantic_results: Number of clips to retrieve from semantic search (default: 10)
            similarity_threshold: Minimum similarity threshold (default: 0.5)
        
        Returns:
            List with the best matching clip
        """
        clips = []
        
        print(f"🔍 Hybrid retrieval for query: '{query}'")
        print(f"   Step 1: Semantic search (top {n_semantic_results} clips, threshold: {similarity_threshold})")
        print(f"   Step 2: Keyword matching on top {n_semantic_results} clips")
        
        # Check if clip collection is available
        if not self.vector_service.check_clip_collection_health():
            print("⚠️  Clip collection is empty or unavailable. Falling back to keyword-only search.")
            return self._fallback_keyword_search(query, topic)
        
        try:
            # Step 1: Semantic search - get top N most similar clips (no threshold filtering)
            # We'll apply threshold on the FINAL combined score, not semantic alone
            semantic_results = self.vector_service.search_similar_clips(
                query=query,
                n_results=n_semantic_results,
                similarity_threshold=1.0  # No threshold - get all top N results
            )
            
            if not semantic_results:
                print("❌ No clips found in semantic search. Returning no clip.")
                return clips  # Return empty list
            
            print(f"✅ Semantic search found {len(semantic_results)} clips (no threshold filter)")
            
            # Step 2: Use ChromaDB metadata directly (no JSON loading needed!)
            # ChromaDB metadata already contains: video_id, clip_id, title, description, 
            # start_time, end_time, topic, video_title
            # Also include the document content which has transcript segment
            candidate_clips = []
            for semantic_result in semantic_results:
                metadata = semantic_result['metadata']
                # ChromaDB returns 'content' field with the full document text (title + description + transcript segment)
                document_content = semantic_result.get('content', '')
                
                # Create clip dict from ChromaDB metadata (already has all needed fields)
                clip_dict = {
                    'title': metadata.get('title', ''),
                    'description': metadata.get('description', ''),
                    'start_time': metadata.get('start_time', 0),
                    'end_time': metadata.get('end_time', 0),
                    'clip_id': metadata.get('clip_id', ''),
                    '_video_id': metadata.get('video_id', ''),
                    '_topic': metadata.get('topic', topic),
                    '_semantic_similarity': semantic_result['similarity'],
                    '_semantic_distance': semantic_result['distance'],
                    '_document_content': document_content  # Include full document for keyword matching
                }
                candidate_clips.append(clip_dict)
            
            print(f"📋 Using {len(candidate_clips)} clips for parallel semantic + keyword scoring")
            
            # Step 3: Parallel semantic + keyword scoring
            # _find_best_clip() calculates both semantic and keyword scores in parallel
            # and combines them: final_score = 0.7 * semantic + 0.3 * (keyword_normalized)
            best_clip = self._find_best_clip(candidate_clips, query)
            
            if best_clip:
                # Use ChromaDB metadata directly - no JSON lookup needed!
                enhanced_clip = {
                    "video_id": best_clip.get('_video_id', ''),
                    "title": best_clip.get('title', 'Unknown'),
                    "description": best_clip.get('description', ''),
                    "start_time": best_clip.get('start_time', 0),
                    "end_time": best_clip.get('end_time', 0),
                    "clip_id": best_clip.get('clip_id', 'clip_1'),
                    "topic": best_clip.get('_topic', topic)
                }
                clips.append(enhanced_clip)
                
                semantic_sim = best_clip.get('_semantic_similarity', 'N/A')
                print(f"✅ Best clip selected: {enhanced_clip['title']} (semantic similarity: {semantic_sim})")
                print(f"   📹 Clip details: {enhanced_clip}")
            else:
                print(f"❌ No suitable clip found after combined scoring (all clips below final threshold).")
                # Return empty - no fallback to keyword-only search
                return clips
        
        except Exception as e:
            print(f"❌ Error in hybrid retrieval: {e}")
            import traceback
            traceback.print_exc()
            print("⚠️  Returning no clip due to error")
            return clips  # Return empty list, no fallback
        
        print(f"🎯 Hybrid retrieval complete: Found {len(clips)} clip(s)")
        
        return clips[:1]  # Return only the best clip
    
    def _fallback_keyword_search(self, query: str, topic: str) -> List[Dict[str, Any]]:
        """
        Fallback to original keyword-only search if semantic search is unavailable.
        This is the original implementation.
        """
        clips = []
        
        metadata_file = "video_metadata_complete.json"
        if not os.path.exists(metadata_file):
            print(f"Metadata file {metadata_file} not found")
            return clips
        
        print(f"🔍 Fallback: Keyword-only search for query: '{query}'")
        
        try:
            with open(metadata_file, 'r', encoding='utf-8') as f:
                all_metadata = json.load(f)
                
                query_lower = query.lower()
                relevant_videos = []
                
                # Search through all videos for relevance
                for video_metadata in all_metadata:
                    video_title = video_metadata.get('title', '').lower()
                    video_topic = video_metadata.get('topic', '').lower()
                    normalized_topic = video_metadata.get('normalized_topic', '').lower()
                    transcript = video_metadata.get('transcript', '').lower()
                    
                    # Calculate relevance score based on multiple factors
                    relevance_score = 0
                    
                    # 1. Check if query keywords appear in video title (highest weight)
                    title_keywords = query_lower.split()
                    for keyword in title_keywords:
                        if len(keyword) > 2:  # Only consider meaningful words
                            if keyword in video_title:
                                relevance_score += 10
                            if keyword in transcript:
                                relevance_score += 5
                    
                    # 2. Check for specific concept matches
                    if 'newton' in query_lower and ('newton' in video_title or 'newton' in transcript):
                        relevance_score += 20
                    if 'law' in query_lower and ('law' in video_title or 'law' in transcript):
                        relevance_score += 15
                    if 'force' in query_lower and ('force' in video_title or 'force' in transcript):
                        relevance_score += 15
                    if 'motion' in query_lower and ('motion' in video_title or 'motion' in transcript):
                        relevance_score += 15
                    if 'inertia' in query_lower and ('inertia' in video_title or 'inertia' in transcript):
                        relevance_score += 15
                    
                    # 3. Check topic relevance (lower weight)
                    if topic.lower() in [video_topic, normalized_topic]:
                        relevance_score += 5
                    
                    # Only include videos with some relevance
                    if relevance_score > 0:
                        relevant_videos.append({
                            'metadata': video_metadata,
                            'score': relevance_score
                        })
                        print(f"  📊 Video: {video_metadata.get('title', 'Unknown')} - Score: {relevance_score}")
                
                # Sort by relevance score (highest first)
                relevant_videos.sort(key=lambda x: x['score'], reverse=True)
                
                # Get clips from top relevant videos (only the most relevant one)
                if relevant_videos:
                    top_video = relevant_videos[0]  # Get only the most relevant video
                    video_metadata = top_video['metadata']
                    video_clips = video_metadata.get('clips', [])
                    
                    if video_clips:
                        # Find the best clip using intelligent scoring
                        best_clip = self._find_best_clip(video_clips, query)
                        if best_clip:
                            # Ensure the clip has all necessary fields
                            enhanced_clip = {
                                "video_id": video_metadata.get('video_id', ''),
                                "title": best_clip.get('title', video_metadata.get('title', 'Unknown')),
                                "description": best_clip.get('description', f"Clip from {video_metadata.get('title', 'Unknown')}"),
                                "start_time": best_clip.get('start_time', 0),
                                "end_time": best_clip.get('end_time', 0),
                                "clip_id": best_clip.get('clip_id', 'clip_1'),
                                "topic": video_metadata.get('topic', 'Unknown')
                            }
                            clips.append(enhanced_clip)
                            print(f"  📹 Added best clip from: {video_metadata.get('title', 'Unknown')}")
                            print(f"  📹 Clip details: {enhanced_clip}")
                        else:
                            print(f"  📭 No suitable clip found for query: '{query}'")
                    else:
                        print(f"  📭 No clips defined for video: {video_metadata.get('title', 'Unknown')}")
        
        except Exception as e:
            print(f"Error in fallback keyword search: {e}")
            return clips
        
        return clips[:1]  # Return only the most relevant clip
    
    def _find_best_clip(self, clips: List[Dict[str, Any]], query: str) -> Optional[Dict[str, Any]]:
        """
        Find the most relevant clip using parallel semantic + keyword approach.
        Combines scores: final_score = 0.7 * semantic + 0.3 * (keyword_normalized)
        
        Returns:
            - Best clip with highest combined score
        """
        if not clips:
            return None
        
        query_lower = query.lower()
        query_words = [w for w in query_lower.split() if len(w) > 2]  # Only meaningful words
        
        # Score each clip with both semantic and keyword approaches (in parallel)
        scored_clips = []
        keyword_scores = []
        
        for clip in clips:
            # 1. Get semantic similarity (already calculated)
            semantic_similarity = clip.get('_semantic_similarity', 0.5)  # Default to 0.5 if missing
            
            # 2. Calculate keyword score
            # Use document content (includes transcript segment) if available, otherwise fallback to title + description
            keyword_score = 0
            clip_title = clip.get('title', '').lower()
            clip_description = clip.get('description', '').lower()
            document_content = clip.get('_document_content', '').lower()
            
            # Use full document content (title + description + transcript) if available
            if document_content:
                clip_text = document_content
            else:
                # Fallback to title + description only
                clip_text = f"{clip_title} {clip_description}".lower()
            
            if query_words:
                # Check how many query words are present
                words_matched = sum(1 for word in query_words if word in clip_text)
                
                # Exact phrase match (highest priority)
                if query_lower in clip_title:
                    keyword_score += 50
                elif query_lower in clip_description:
                    keyword_score += 40
                elif query_lower in clip_text:
                    keyword_score += 30
                
                # All query words present (strong signal)
                if words_matched == len(query_words):
                    keyword_score += 30
                    # Bonus if all words in title
                    if all(word in clip_title for word in query_words):
                        keyword_score += 20
                
                # Partial match - proportional score
                elif words_matched > 0:
                    keyword_score += (words_matched / len(query_words)) * 25
                
                # Individual word matching (bonus)
                for word in query_words:
                    if word in clip_title:
                        keyword_score += 15
                    elif word in clip_description:
                        keyword_score += 10
            else:
                # No query words, use default keyword score
                keyword_score = 50  # Default score if no meaningful words
            
            keyword_scores.append(keyword_score)
            scored_clips.append((clip, semantic_similarity, keyword_score))
            
            print(f"    '{clip.get('title', 'Unknown')}': Semantic={semantic_similarity:.3f}, Keyword={keyword_score:.1f}")
        
        # 3. Normalize keyword scores using a fixed maximum scale
        # Use a fixed maximum expected keyword score (100) instead of relative normalization
        # This prevents the top score from always being 1.0
        FIXED_KEYWORD_MAX = 100.0  # Fixed normalization scale
        
        # 4. Calculate final combined score: 0.7 * semantic + 0.3 * (keyword_normalized)
        final_scores = []
        for clip, semantic_score, keyword_score in scored_clips:
            # Normalize keyword: keyword / FIXED_KEYWORD_MAX (cap at 1.0)
            # This ensures consistent normalization regardless of the max score in the batch
            keyword_normalized = min(1.0, keyword_score / FIXED_KEYWORD_MAX)
            
            # Combined score: 70% semantic + 30% keyword (normalized)
            # Semantic is already 0-1 range, keyword_normalized is also 0-1 range
            final_score = 0.7 * semantic_score + 0.3 * keyword_normalized
            
            final_scores.append((clip, final_score, semantic_score, keyword_score, keyword_normalized))
        
        # 5. Sort by final score (highest first)
        final_scores.sort(key=lambda x: x[1], reverse=True)
        
        # 6. Apply final threshold (combined score threshold)
        FINAL_THRESHOLD = 0.3  # Minimum combined score to accept a clip
        
        # Filter clips that meet final threshold
        valid_clips = [(clip, final, sem, kw, kw_norm) for clip, final, sem, kw, kw_norm in final_scores 
                       if final >= FINAL_THRESHOLD]
        
        if not valid_clips:
            print(f"  ❌ No clips passed final combined threshold ({FINAL_THRESHOLD})")
            if final_scores:
                print(f"     Top scores:")
                for clip, final, sem, kw, kw_norm in final_scores[:3]:
                    print(f"     - {clip.get('title', 'Unknown')}: Final={final:.3f} (Sem={sem:.3f}, Kw={kw_norm:.3f})")
            return None
        
        # 7. Return best clip (highest final score among valid clips)
        best_clip, best_final, best_sem, best_kw, best_kw_norm = valid_clips[0]
        print(f"  🎯 Best clip: {best_clip.get('title', 'Unknown')}")
        print(f"     Final: {best_final:.3f} (Semantic: {best_sem:.3f} * 0.7 + Keyword: {best_kw:.1f} -> {best_kw_norm:.3f} * 0.3)")
        return best_clip