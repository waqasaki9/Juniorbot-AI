from langchain_openai import ChatOpenAI
from langchain_groq import ChatGroq
from typing import List, Dict, Any, Optional
from app.core.config import settings
import json
import random
import re
from functools import lru_cache

class QuizService:
    def __init__(self):
        print(f"=== QUIZ SERVICE INITIALIZATION ===")
        print(f"Groq API key available: {'Yes' if settings.groq_api_key else 'No'}")
        print(f"OpenAI API key available: {'Yes' if settings.openai_api_key else 'No'}")
        print(f"Groq API key: {settings.groq_api_key[:10] if settings.groq_api_key else 'None'}...")
        print(f"OpenAI API key: {settings.openai_api_key[:10] if settings.openai_api_key else 'None'}...")
        
        try:
            if settings.groq_api_key:
                print(f"Initializing Groq LLM with API key: {settings.groq_api_key[:10]}...")
                self.llm = ChatGroq(
                    api_key=settings.groq_api_key,
                    model=getattr(settings, "groq_model", "llama3-70b-8192"),
                    temperature=0.8
                )
                print("Groq LLM initialized successfully")
            elif settings.openai_api_key:
                print(f"Initializing OpenAI LLM with API key: {settings.openai_api_key[:10]}...")
                self.llm = ChatOpenAI(
                    api_key=settings.openai_api_key,
                    model="gpt-3.5-turbo",
                    temperature=0.8
                )
                print("OpenAI LLM initialized successfully")
            else:
                print("WARNING: No API keys found! Using fallback quiz generation only.")
                self.llm = None
        except Exception as e:
            print(f"ERROR initializing LLM: {e}")
            self.llm = None
    
    def generate_quiz(self, topic: str, intelligence_level: str = "intermediate") -> Dict[str, Any]:
        """Generate a quiz for the requested topic suitable for grades 6-8."""
        
        print(f"=== QUIZ SERVICE DEBUG ===")
        print(f"Generating quiz for topic: {topic}")
        print(f"Intelligence level: {intelligence_level}")
        
        if not self.llm:
            raise ValueError("LLM not configured. Please set an API key for quiz generation.")
        
        attempts = [
            ("primary", self._build_primary_prompt(topic, intelligence_level, force_topic_terms=False)),
            ("keyword_enforced", self._build_primary_prompt(topic, intelligence_level, force_topic_terms=True))
        ]
        
        last_error = None
        
        for label, prompt in attempts:
            try:
                formatted_questions = self._invoke_llm_prompt(prompt)
                if self._questions_match_topic(topic, formatted_questions):
                    print(f"{label} attempt succeeded with on-topic questions.")
                    return self._format_quiz_result(topic, intelligence_level, formatted_questions)
                
                print(f"{label} attempt produced off-topic questions. Retrying with stricter instructions.")
            except Exception as e:
                last_error = e
                print(f"{label} attempt failed: {e}")
        
        # Final attempt with specialized fallback prompt (still AI-based)
        try:
            return self._generate_ai_fallback_quiz(topic, intelligence_level)
        except Exception as e:
            last_error = e
            print(f"Fallback AI generation failed: {e}")
        
        raise ValueError(f"Unable to generate quiz for topic '{topic}' after multiple attempts: {last_error}")
    
    def _build_primary_prompt(
        self,
        topic: str,
        intelligence_level: str,
        force_topic_terms: bool = False,
        extra_requirements: Optional[str] = None
    ) -> str:
        """Construct the base prompt sent to the LLM."""
        keyword_list = self._extract_topic_keywords(topic) or [topic]
        keyword_text = ", ".join(keyword_list)
        keyword_clause = ""
        
        if force_topic_terms:
            keyword_clause = f"""
        7. Explicitly mention the keywords ({keyword_text}) in each question or explanation.
        8. Do NOT switch to any other topic; stay focused on {topic}.
        """
        extra_clause = f"\n        {extra_requirements.strip()}\n" if extra_requirements else ""
        
        prompt = f"""
        You are an expert educator for middle school (grades 6-8). Generate exactly {settings.QUIZ_QUESTIONS_COUNT}
        multiple-choice questions STRICTLY about: {topic}
        
        CRITICAL REQUIREMENTS:
        1. Create EXACTLY {settings.QUIZ_QUESTIONS_COUNT} questions (no more, no less)
        2. Each question must have exactly 4 options labeled A, B, C, D
        3. Only ONE option should be correct
        4. Questions must be suitable for students in grades 6-8 and align with a {intelligence_level} difficulty
        5. Focus specifically on the topic: {topic}
        6. Make questions engaging and relevant
        {keyword_clause}{extra_clause}
        FORMAT EACH QUESTION EXACTLY LIKE THIS:
        {{
            "question": "What is the main process by which plants convert sunlight into energy?",
            "options": ["A. Respiration", "B. Photosynthesis", "C. Digestion", "D. Excretion"],
            "correct_answer": "B",
            "explanation": "Photosynthesis is the process where plants use sunlight to convert carbon dioxide and water into glucose and oxygen."
        }}
        
        IMPORTANT: Return ONLY the JSON array. No additional text, no explanations, just the JSON.
        """
        return prompt
    
    def _invoke_llm_prompt(self, prompt: str) -> List[Dict[str, Any]]:
        """Call the LLM with the given prompt and return validated questions."""
        print("Attempting AI generation with prompt (truncated):")
        print(prompt[:500])
        
        response = self.llm.invoke(prompt)
        response_text = response.content.strip()
        print(f"AI response received: {response_text[:200]}...")
        
        if "```json" in response_text:
            response_text = response_text.split("```json")[1].split("```")[0]
        elif "```" in response_text:
            response_text = response_text.split("```")[1].split("```")[0]
        
        print(f"Cleaned response: {response_text[:200]}...")
        
        questions = json.loads(response_text)
        if not isinstance(questions, list) or len(questions) != settings.QUIZ_QUESTIONS_COUNT:
            raise ValueError(
                f"Invalid question format or count. Expected {settings.QUIZ_QUESTIONS_COUNT}, "
                f"got {len(questions) if isinstance(questions, list) else 'not a list'}"
            )
        
        formatted_questions = []
        for i, q in enumerate(questions):
            if not all(key in q for key in ["question", "options", "correct_answer"]):
                raise ValueError(f"Question {i+1} missing required fields: {list(q.keys())}")
            
            if not isinstance(q["options"], list) or len(q["options"]) != 4:
                raise ValueError(f"Question {i+1} must have exactly 4 options. Got {len(q['options'])}")
            
            if q["correct_answer"] not in ["A", "B", "C", "D"]:
                raise ValueError(f"Question {i+1} must have correct answer A, B, C, or D. Got: {q['correct_answer']}")
            
            formatted_questions.append({
                "id": i + 1,
                "question": q["question"],
                "options": q["options"],
                "correct_answer": q["correct_answer"],
                "explanation": q.get("explanation", f"Correct answer: {q['correct_answer']}")
            })
        
        return formatted_questions
    
    def _format_quiz_result(self, topic: str, intelligence_level: str, questions: List[Dict[str, Any]]) -> Dict[str, Any]:
        quiz_id = random.randint(1000, 9999)
        result = {
            "quiz_id": quiz_id,
            "topic": topic,
            "intelligence_level": intelligence_level,
            "questions": questions,
            "total_questions": len(questions)
        }
        print(f"Successfully generated quiz with ID: {quiz_id}")
        return result
    
    def _generate_ai_fallback_quiz(self, topic: str, intelligence_level: str) -> Dict[str, Any]:
        """Generate an additional AI attempt with stricter instructions."""
        
        print(f"Using AI fallback for topic: {topic}")
        extra_rules = (
            "Provide a mix of conceptual and numerical problems, and ensure every question explicitly references the "
            "topic keywords so it is clear the quiz is about the requested subject."
        )
        prompt = self._build_primary_prompt(
            topic,
            intelligence_level,
            force_topic_terms=True,
            extra_requirements=extra_rules
        )
        
        formatted_questions = self._invoke_llm_prompt(prompt)
        if not self._questions_match_topic(topic, formatted_questions):
            raise ValueError("Fallback AI output still does not match the requested topic.")
        
        return self._format_quiz_result(topic, intelligence_level, formatted_questions)
    
    def _questions_match_topic(self, topic: str, questions: List[Dict[str, Any]]) -> bool:
        """Ensure generated questions stay on topic."""
        keywords = self._extract_topic_keywords(topic)
        if not keywords:
            return True
        
        question_matches = 0
        distinct_keywords_seen = set()
        
        for question in questions:
            full_text = " ".join([
                question.get("question", ""),
                " ".join(question.get("options", [])),
                question.get("explanation", "")
            ]).lower()
            
            matches_this_question = [
                kw for kw in keywords if kw in full_text
            ]
            
            if matches_this_question:
                question_matches += 1
                distinct_keywords_seen.update(matches_this_question)
        
        min_question_matches = max(1, len(questions) // 2)
        min_distinct_keywords = min(len(keywords), 2)
        
        return question_matches >= min_question_matches and len(distinct_keywords_seen) >= min_distinct_keywords
    
    @lru_cache(maxsize=256)
    def _extract_topic_keywords(self, topic: str) -> List[str]:
        topic = topic.lower()
        tokens = re.split(r'[^a-z0-9]+', topic)
        stopwords = {
            "quiz", "test", "exam",
            "introduction", "overview",
            "concept", "concepts", "topic", "topics",
            "learn", "learning", "basic", "basics",
            "about", "general", "fundamental", "fundamentals", "guide"
        }
        keywords = []
        
        for token in tokens:
            if not token or len(token) < 3 or token in stopwords:
                continue
            
            keywords.append(token)
            
            # Add singular form if token ends with 's'
            if token.endswith('s') and len(token) > 3:
                singular = token[:-1]
                if singular not in keywords:
                    keywords.append(singular)
        
        # Deduplicate while preserving order
        seen = set()
        deduped = []
        for kw in keywords:
            if kw not in seen:
                deduped.append(kw)
                seen.add(kw)
        
        # If nothing useful remains, fall back to the longest non-stopword token
        if not deduped:
            filtered = [t for t in tokens if t not in stopwords and t]
            filtered.sort(key=len, reverse=True)
            if filtered:
                deduped.append(filtered[0])
        
        return deduped
    
    def grade_quiz(self, quiz_data: Dict[str, Any], user_answers: Dict[int, str]) -> Dict[str, Any]:
        """Grade a quiz and return results"""
        questions = quiz_data["questions"]
        correct_answers = 0
        total_questions = len(questions)
        
        # Grade each question
        graded_questions = []
        for question in questions:
            question_id = question["id"]
            user_answer = user_answers.get(question_id, "")
            is_correct = user_answer == question["correct_answer"]
            
            if is_correct:
                correct_answers += 1
            
            graded_questions.append({
                "question_id": question_id,
                "question": question["question"],
                "user_answer": user_answer,
                "correct_answer": question["correct_answer"],
                "is_correct": is_correct,
                "explanation": question["explanation"]
            })
        
        # Calculate score
        score = correct_answers / total_questions if total_questions > 0 else 0
        
        # Determine new intelligence level based on performance
        new_intelligence_level = self._determine_new_intelligence_level(
            score, 
            quiz_data["intelligence_level"]
        )
        
        return {
            "score": score,
            "total_questions": total_questions,
            "correct_answers": correct_answers,
            "intelligence_level": quiz_data["intelligence_level"],
            "new_intelligence_level": new_intelligence_level,
            "graded_questions": graded_questions,
            "passed": score >= settings.QUIZ_PASS_THRESHOLD
        }
    
    def _determine_new_intelligence_level(self, score: float, current_level: str) -> str:
        """Determine new intelligence level based on quiz performance"""
        
        if current_level == "beginner":
            if score >= 0.8:  # 80% or higher
                return "intermediate"
            else:
                return "beginner"
        
        elif current_level == "intermediate":
            if score >= 0.9:  # 90% or higher
                return "advanced"
            elif score < 0.6:  # Below 60%
                return "beginner"
            else:
                return "intermediate"
        
        elif current_level == "advanced":
            if score < 0.7:  # Below 70%
                return "intermediate"
            else:
                return "advanced"
        
        return current_level 