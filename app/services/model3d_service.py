import requests
from typing import Dict, Any, Optional, List
import re

class Model3DService:
    def __init__(self):
        self.base_url = "https://sketchfab.com/v3"
        self.search_url = f"{self.base_url}/search"
    
    def search_models(self, query: str, topic: str = "physics") -> Optional[Dict[str, Any]]:
        """Search for 3D models on Sketchfab and return the best one"""
        try:
            # Build search query
            search_query = self._build_search_query(query, topic)
            print(f"🔍 Searching Sketchfab for: '{search_query}' (Topic: {topic})")
            
            # Search parameters
            # Include all models: downloadable, non-downloadable, free, and paid
            # Users are viewing only (via embed), so we want the full range of available models
            # 
            # Note: Sketchfab API v3 search endpoint returns:
            # - Both downloadable and non-downloadable models (by default)
            # - Free models (paid/store items may require different endpoints)
            # - All models can be embedded and viewed regardless of download/price status
            # 
            # We don't filter by downloadable status or price since users only view via embed URL
            params = {
                'q': search_query,
                'type': 'models',
                'count': 10,  # Get more results for better filtering
                'sort_by': 'relevance'
                # No filters applied - we want all models (downloadable, non-downloadable, free, paid)
                # The embed URL works for viewing all model types
            }
            
            # Make request to Sketchfab API
            response = requests.get(self.search_url, params=params)
            
            if response.status_code == 200:
                data = response.json()
                results = data.get('results', [])
                
                if results:
                    print(f"✅ Found {len(results)} models on Sketchfab")
                    # Find the best model from results
                    best_model = self._find_best_model(results, query, topic)
                    if best_model:
                        formatted_model = self._format_model_for_display(best_model)
                        if formatted_model:
                            print(f"✅ Formatted model for display: {formatted_model.get('name', 'Unknown')} (UID: {formatted_model.get('uid', 'N/A')})")
                            return formatted_model
                        else:
                            print("❌ Failed to format model for display (missing UID)")
                            return None
                    else:
                        print("❌ No suitable model found after filtering")
                        return None
                else:
                    print("❌ No models found in search results")
                    return None
            else:
                print(f"❌ Sketchfab search failed: {response.status_code}")
                return None
                
        except Exception as e:
            print(f"❌ Error during search: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def _get_specific_subject(self, topic: str) -> str:
        """Map topic to specific subject (Physics, Chemistry, Biology, etc.) instead of generic course"""
        topic_lower = topic.lower()
        
        # Direct topic to subject mapping
        topic_to_subject = {
            'physics': 'Physics',
            'chemistry': 'Chemistry',
            'biology': 'Biology',
            'mathematics': 'Mathematics',
            'math': 'Mathematics',
            'astronomy': 'Astronomy',
            'geology': 'Geology',
            'engineering': 'Engineering',
            'technology': 'Technology',
            'computer_science': 'Technology',
            'computer science': 'Technology'
        }
        
        # Check direct mapping first
        if topic_lower in topic_to_subject:
            return topic_to_subject[topic_lower]
        
        # Check for keywords in topic name
        if any(word in topic_lower for word in ['physics', 'force', 'motion', 'energy', 'gravity', 'velocity', 'acceleration', 'mass', 'momentum', 'wave', 'sound', 'light', 'electric', 'magnetic', 'nuclear']):
            return 'Physics'
        elif any(word in topic_lower for word in ['chemistry', 'chemical', 'molecular', 'atom', 'compound', 'reaction', 'element', 'periodic']):
            return 'Chemistry'
        elif any(word in topic_lower for word in ['biology', 'biological', 'cell', 'organism', 'dna', 'gene', 'protein', 'enzyme', 'tissue', 'organ', 'species', 'anatomy']):
            return 'Biology'
        elif any(word in topic_lower for word in ['astronomy', 'space', 'cosmic', 'celestial', 'planet', 'star', 'galaxy', 'universe', 'solar system']):
            return 'Astronomy'
        elif any(word in topic_lower for word in ['geology', 'earth', 'mineral', 'geological', 'rock', 'crystal', 'fossil', 'volcano', 'earthquake']):
            return 'Geology'
        elif any(word in topic_lower for word in ['mathematics', 'math', 'algebra', 'geometry', 'calculus', 'statistics', 'trigonometry', 'equation']):
            return 'Mathematics'
        elif any(word in topic_lower for word in ['engineering', 'mechanical', 'electrical', 'civil', 'chemical', 'aerospace', 'structural']):
            return 'Engineering'
        elif any(word in topic_lower for word in ['technology', 'tech', 'computer', 'programming', 'software', 'hardware', 'digital', 'electronic']):
            return 'Technology'
        
        # Default fallback
        return 'Science'
    
    def _build_search_query(self, query: str, topic: str) -> str:
        """Build search query in format: '<topic> <subject>'"""
        # Remove common stop words and punctuation
        stop_words = {'what', 'is', 'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'from', 'up', 'about', 'into', 'through', 'during', 'before', 'after', 'above', 'below', 'between', 'among', 'are', 'do', 'does', 'did', 'will', 'would', 'could', 'should', 'can', 'may', 'might', 'how', 'why', 'when', 'where', 'which', 'who', 'explain', 'tell', 'me', 'about', 'describe', 'show', 'does', 'work', 'works'}
        
        # Clean the query and extract meaningful words
        words = re.findall(r'\b\w+\b', query.lower())
        meaningful_words = [word for word in words if word not in stop_words and len(word) > 2]
        
        # If no meaningful words found, use original words (excluding very short ones)
        if not meaningful_words:
            meaningful_words = [word for word in words if len(word) > 2]
        
        # Extract keyword(s) - preserve word order to capture phrases like "human heart", "solar system", etc.
        if meaningful_words:
            # Preserve original order from query to maintain phrase structure
            # Take first 2-3 consecutive meaningful words to form a phrase
            # This ensures "human heart" stays together, not "heart human"
            max_words = min(3, len(meaningful_words))  # Take up to 3 words
            selected_words = meaningful_words[:max_words]
            
            # If we have multiple words, join them to form a phrase
            if len(selected_words) > 1:
                # Capitalize each word for proper phrase formatting
                main_keyword = ' '.join([w.capitalize() for w in selected_words])
            else:
                # Single word - capitalize it
                main_keyword = selected_words[0].capitalize() if selected_words else ""
        else:
            # Fallback: use topic name if it's not "general"
            main_keyword = topic.capitalize() if topic and topic != "general" else "Science"
        
        # Get specific subject (Physics, Chemistry, Biology, etc.) instead of generic course
        subject = self._get_specific_subject(topic)
        
        # Build query in the format: "<topic> <subject>"
        search_query = f"{main_keyword} {subject}"
        
        print(f"🔍 Built Sketchfab search query: '{search_query}' (from query: '{query}', topic: '{topic}', subject: '{subject}')")
        
        return search_query
    
    def _find_best_model(self, models: List[Dict[str, Any]], query: str, topic: str) -> Optional[Dict[str, Any]]:
        """Find the best model from search results based on relevance and quality"""
        if not models:
            return None
        
        scored_models = []
        
        # Define topic-specific scoring terms for better relevance
        topic_scoring_terms = {
            "physics": {
                "boost": ['physics', 'science', 'mechanical', 'engineering', 'force', 'motion', 'gravity', 'energy', 'acceleration', 'velocity', 'mass', 'friction', 'momentum', 'kinetic', 'potential', 'wave', 'sound', 'light', 'electric', 'magnetic', 'nuclear', 'atom', 'molecule', 'particle'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "science": {
                "boost": ['science', 'scientific', 'laboratory', 'research', 'experiment', 'molecular', 'chemical', 'biological', 'anatomy', 'medical', 'laboratory', 'microscope', 'test tube', 'beaker'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "chemistry": {
                "boost": ['chemistry', 'chemical', 'molecular', 'laboratory', 'molecule', 'atom', 'compound', 'reaction', 'beaker', 'test tube', 'flask', 'bunsen burner', 'periodic table'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "biology": {
                "boost": ['biology', 'biological', 'anatomy', 'medical', 'cell', 'organism', 'dna', 'gene', 'protein', 'enzyme', 'tissue', 'organ', 'system', 'species', 'heart', 'brain', 'skeleton'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "technology": {
                "boost": ['technology', 'tech', 'digital', 'electronic', 'computer', 'programming', 'software', 'hardware', 'circuit', 'chip', 'device', 'smartphone', 'laptop'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "engineering": {
                "boost": ['engineering', 'technical', 'mechanical', 'structural', 'design', 'build', 'construct', 'structure', 'bridge', 'building', 'road', 'tunnel', 'dam', 'skyscraper'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "mathematics": {
                "boost": ['mathematics', 'math', 'geometric', 'mathematical', 'equation', 'algebra', 'geometry', 'calculus', 'statistics', 'probability', 'graph', 'plot', 'function'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "astronomy": {
                "boost": ['astronomy', 'space', 'cosmic', 'celestial', 'planet', 'star', 'galaxy', 'universe', 'solar system', 'moon', 'sun', 'earth', 'mars', 'jupiter'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "geology": {
                "boost": ['geology', 'earth', 'mineral', 'geological', 'rock', 'crystal', 'mineral', 'fossil', 'volcano', 'earthquake', 'mountain', 'cave', 'canyon'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            },
            "computer_science": {
                "boost": ['computer', 'programming', 'digital', 'software', 'code', 'algorithm', 'data', 'database', 'network', 'internet', 'web', 'app', 'application'],
                "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
            }
        }
        
        # Get scoring terms for the current topic
        scoring_terms = topic_scoring_terms.get(topic, {
            "boost": ['science', 'educational', 'learning'],
            "penalty": ['character', 'game', 'fantasy', 'anime', 'cartoon', 'furniture', 'clothing', 'food', 'vehicle', 'building', 'landscape']
        })
        
        # Extract main keyword phrase from query for exact matching
        # Remove stop words and get meaningful phrase (similar to _build_search_query logic)
        stop_words = {'what', 'is', 'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by', 'from', 'up', 'about', 'into', 'through', 'during', 'before', 'after', 'above', 'below', 'between', 'among', 'are', 'do', 'does', 'did', 'will', 'would', 'could', 'should', 'can', 'may', 'might', 'how', 'why', 'when', 'where', 'which', 'who', 'explain', 'tell', 'me', 'about', 'describe', 'show', 'does', 'work', 'works'}
        words = re.findall(r'\b\w+\b', query.lower())
        meaningful_words = [word for word in words if word not in stop_words and len(word) > 2]
        if not meaningful_words:
            meaningful_words = [word for word in words if len(word) > 2]
        
        # Create main keyword phrase (up to 3 words) for exact matching
        if meaningful_words:
            max_words = min(3, len(meaningful_words))
            main_keyword_phrase = ' '.join(meaningful_words[:max_words])
        else:
            main_keyword_phrase = query.lower().strip()
        
        # Minimum score threshold - models must have meaningful relevance
        # At least one query word match (15 points) or one boost term (20 points) indicates relevance
        MIN_SCORE_THRESHOLD = 15  # Meaningful threshold: requires at least some relevance
        
        for model in models:
            score = 0
            title = model.get('name', '').lower()
            tags = []
            raw_tags = model.get('tags', [])
            for tag in raw_tags:
                if isinstance(tag, dict):
                    tags.append(tag.get('name', '').lower())
                else:
                    tags.append(str(tag).lower())
            description = model.get('description', '').lower()
            tags_text = ' '.join(tags)
            
            # PRIORITY 1: Check TITLE first (exact phrase OR individual words)
            # Title matches should ALWAYS rank higher than description matches
            exact_phrase_in_title = False
            exact_phrase_in_tags = False
            exact_phrase_in_description = False
            words_in_title = False
            title_match_score = 0
            exact_phrase_score = 0
            
            # First, check if query words appear in title (even if not exact phrase)
            # This ensures title matches are prioritized over description matches
            query_words = query.lower().split()
            query_words_clean = [w for w in query_words if len(w) > 2]
            
            if main_keyword_phrase:
                phrase_words = main_keyword_phrase.split()
                # Check how many phrase words appear in title
                phrase_words_in_title = [word for word in phrase_words if word in title]
                query_words_in_title = [word for word in query_words_clean if word in title]
                
                if phrase_words_in_title or query_words_in_title:
                    words_in_title = True
                    # Give significant weight to title word matches
                    # This should beat description phrase matches
                    title_match_score = len(phrase_words_in_title) * 80 + len(query_words_in_title) * 40
                    print(f"    📌 Query words in title: {len(phrase_words_in_title)} phrase words, {len(query_words_in_title)} query words -> +{title_match_score}")
            
            score += title_match_score
            
            # PRIORITY 1b: Exact phrase match (additional bonus on top of title word matches)
            if main_keyword_phrase and len(main_keyword_phrase) > 3:  # Only for meaningful phrases
                # Check for exact phrase match (case-insensitive, word boundary aware)
                phrase_pattern = re.compile(r'\b' + re.escape(main_keyword_phrase) + r'\b', re.IGNORECASE)
                
                if phrase_pattern.search(title):
                    exact_phrase_score = 200  # Additional bonus for exact phrase in title (on top of word matches)
                    exact_phrase_in_title = True
                    print(f"    🎯 Exact phrase match in title: '{main_keyword_phrase}' -> +200")
                elif phrase_pattern.search(tags_text):
                    # Only check tags/description if NO title word matches
                    # If title has words, skip description matches
                    if not words_in_title:
                        exact_phrase_score = 100  # Lower bonus for exact phrase in tags
                        exact_phrase_in_tags = True
                        print(f"    🎯 Exact phrase match in tags: '{main_keyword_phrase}' -> +100")
                    else:
                        print(f"    ⏭️  Skipping tag/description match (title has query words)")
                elif phrase_pattern.search(description):
                    # Only check description if NO title word matches
                    if not words_in_title:
                        exact_phrase_score = 50  # Much lower bonus for exact phrase in description
                        exact_phrase_in_description = True
                        print(f"    🎯 Exact phrase match in description: '{main_keyword_phrase}' -> +50")
                    else:
                        print(f"    ⏭️  Skipping description match (title has query words)")
            
            score += exact_phrase_score
            has_exact_match = exact_phrase_in_title or exact_phrase_in_tags or exact_phrase_in_description
            
            # Topic-specific scoring using the new scoring system
            # IMPORTANT: Only apply boost terms that are relevant to the query
            # This prevents irrelevant models (e.g., "Human Heart") from scoring high
            # when searching for "circulatory system" just because "heart" is a boost term
            boost_terms = scoring_terms["boost"]
            penalty_terms = scoring_terms["penalty"]
            
            # Extract query-relevant words (from main keyword phrase and query)
            query_relevant_words = set()
            if main_keyword_phrase:
                query_relevant_words.update(main_keyword_phrase.split())
            query_words_list = query.lower().split()
            query_relevant_words.update([w for w in query_words_list if len(w) > 2])
            
            # Only apply boost terms if they match the query or if we have exact phrase match in TITLE
            # This prevents generic boost terms from overriding exact matches
            # IMPORTANT: If exact phrase is only in description/tags (not title), reduce boost term weights
            for term in boost_terms:
                # Apply boost only if:
                # 1. The term is actually in the query (query-relevant), OR
                # 2. We have exact phrase match in TITLE (boost is just a small bonus)
                if term in query_relevant_words or exact_phrase_in_title:
                    # Models with exact phrase in TITLE get small boost bonus
                    # Models with exact phrase only in description/tags get NO boost from unrelated terms
                    # Models without exact match get normal weight but only if query-relevant
                    if exact_phrase_in_title:
                        # Exact phrase in title: small boost for all relevant terms
                        boost_weight_title = 10
                        boost_weight_tags = 7
                        boost_weight_desc = 5
                    elif exact_phrase_in_tags or exact_phrase_in_description:
                        # Exact phrase only in tags/description: only boost if term is in query
                        boost_weight_title = 10 if term in query_relevant_words else 0
                        boost_weight_tags = 7 if term in query_relevant_words else 0
                        boost_weight_desc = 5 if term in query_relevant_words else 0
                    else:
                        # No exact match: only boost if query-relevant
                        boost_weight_title = 15 if term in query_relevant_words else 0
                        boost_weight_tags = 10 if term in query_relevant_words else 0
                        boost_weight_desc = 5 if term in query_relevant_words else 0
                    
                    if boost_weight_title > 0 and term in title:
                        score += boost_weight_title
                    if boost_weight_tags > 0 and term in tags:
                        score += boost_weight_tags
                    if boost_weight_desc > 0 and term in description:
                        score += boost_weight_desc
            
            # Penalize non-topic models
            for term in penalty_terms:
                if term in title or term in tags:
                    score -= 10
            
            # PRIORITY 2: Additional word matching (only if not already covered by title_match_score)
            # This is for edge cases where title words weren't counted in PRIORITY 1
            # IMPORTANT: If words already matched in title (words_in_title = True), skip this section
            # to avoid double-counting and ensure title priority
            if not words_in_title and not exact_phrase_in_title:
                # Only apply additional word matching if title has NO query words
                # This ensures title matches are fully prioritized
                word_match_weight_title = 15  # High weight for title (shouldn't reach here if title has words)
                word_match_weight_tags = 10
                word_match_weight_desc = 3  # Very low weight for description
                
                # Count matches (but this should rarely execute due to words_in_title check)
                for word in query_words_clean:
                    if word in title:
                        score += word_match_weight_title
                    elif word in tags:
                        score += word_match_weight_tags
                    elif word in description:
                        # Only give minimal points for description if title has no words
                        score += word_match_weight_desc
            
            # Quality indicators (small tie-breaker, not main factor)
            view_count = model.get('view_count', 0)
            like_count = model.get('like_count', 0)
            
            # Boost for popular models (but not too much - only as final tie-breaker)
            if view_count > 1000:
                score += 2  # Reduced from 5 to 2
            if like_count > 100:
                score += 2  # Reduced from 5 to 2
            
            scored_models.append((model, score))
        
        # Sort by score (highest first)
        scored_models.sort(key=lambda x: x[1], reverse=True)
        
        # Log top 3 scores for debugging
        print(f"📊 Top model scores:")
        for i, (model, score) in enumerate(scored_models[:3]):
            print(f"  {i+1}. {model.get('name', 'Unknown')}: {score} points")
        
        # Return the best model only if it meets minimum threshold
        # This ensures we don't return irrelevant models
        if scored_models and scored_models[0][1] >= MIN_SCORE_THRESHOLD:
            best_model = scored_models[0][0]
            print(f"🏆 Best model: {best_model.get('name', 'Unknown')} (Score: {scored_models[0][1]}, Threshold: {MIN_SCORE_THRESHOLD})")
            # Return raw model - formatting will be done in search_models
            return best_model
        
        print(f"📭 No suitable model found (best score: {scored_models[0][1] if scored_models else 0}, required: {MIN_SCORE_THRESHOLD})")
        return None
    
    def get_model_embed_html(self, model_uid: str) -> str:
        """Generate HTML for embedding a Sketchfab model"""
        embed_url = f"https://sketchfab.com/models/{model_uid}/embed"
        return f'<iframe title="3D Model" frameborder="0" allowfullscreen mozallowfullscreen="true" webkitallowfullscreen="true" src="{embed_url}" style="width: 100%; height: 100%;"></iframe>'
    
    def _format_model_for_display(self, model: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Format model data for frontend display"""
        try:
            model_uid = model.get('uid')
            if not model_uid:
                print("⚠️ Warning: Model missing UID, cannot format for display")
                print(f"   Model keys: {list(model.keys())}")
                return None
            
            # Get thumbnail URL safely
            thumbnail_url = ''
            try:
                thumbnails = model.get('thumbnails', {})
                if thumbnails and isinstance(thumbnails, dict):
                    images = thumbnails.get('images', [])
                    if images and isinstance(images, list) and len(images) > 0:
                        thumbnail_url = images[0].get('url', '')
            except Exception as e:
                print(f"⚠️ Warning: Could not extract thumbnail: {e}")
            
            formatted = {
                'name': model.get('name', 'Unknown Model'),
                'title': model.get('name', 'Unknown Model'),  # Alias for frontend compatibility
                'uid': model_uid,
                'author': model.get('user', {}).get('display_name', 'Unknown Author') if isinstance(model.get('user'), dict) else 'Unknown Author',
                'embed_url': f"https://sketchfab.com/models/{model_uid}/embed",
                'view_url': f"https://sketchfab.com/models/{model_uid}",
                'description': model.get('description', ''),
                'thumbnail': thumbnail_url
            }
            
            print(f"📦 Formatted model: name='{formatted['name']}', uid='{formatted['uid']}', embed_url='{formatted['embed_url']}'")
            return formatted
            
        except Exception as e:
            print(f"❌ Error formatting model for display: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def get_model_info_display(self, model: Dict[str, Any]) -> Dict[str, str]:
        """Get formatted model information for display (legacy method)"""
        return {
            'title': model.get('name', 'Unknown Model'),
            'author': model.get('user', {}).get('display_name', 'Unknown Author'),
            'embed_url': f"https://sketchfab.com/models/{model.get('uid')}/embed",
            'view_url': f"https://sketchfab.com/models/{model.get('uid')}"
        }
    
    def debug_search_query(self, query: str, topic: str) -> str:
        """Debug method to show what search query would be generated"""
        search_query = self._build_search_query(query, topic)
        return f"Query: '{query}' | Topic: '{topic}' | Search: '{search_query}'"
