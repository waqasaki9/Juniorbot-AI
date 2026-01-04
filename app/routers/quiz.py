from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import User, QuizAttempt, QuizQuestion, SearchHistory
from app.schemas import QuizRequest, QuizResponse, QuizSubmission, QuizResult
from app.services.auth_service import AuthService
from app.services.quiz_service import QuizService
from app.services.course_performance_service import CoursePerformanceService
from app.core.config import settings
from collections import Counter
import random

router = APIRouter()
auth_service = AuthService()
quiz_service = QuizService()
security = HTTPBearer()

# Shared quiz store (in production, use Redis or database)
quiz_store = {}

def get_favorite_topics(db: Session, user_id: int) -> list:
    """Get user's favorite topics based on search history"""
    history = db.query(SearchHistory).filter(
        SearchHistory.user_id == user_id
    ).all()
    
    topics = [entry.topic for entry in history if entry.topic]
    topic_counts = Counter(topics)
    
    # Return top 3 most searched topics
    return [topic for topic, count in topic_counts.most_common(3)]

@router.post("/generate", response_model=QuizResponse)
def generate_quiz(
    request: QuizRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Generate a quiz based on topic and user history"""
    user = auth_service.get_current_user(db, credentials.credentials)
    topic = (request.topic or "").strip()
    if not topic:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Topic is required to generate a quiz"
        )
    
    # Generate quiz
    print(f"Calling quiz service to generate quiz...")
    
    # Get course-specific intelligence level for this topic
    course_intelligence_level = CoursePerformanceService.get_course_intelligence_level(db, user.id, topic)
    print(f"Using course-specific intelligence level: {course_intelligence_level} for topic: {topic}")
    
    quiz_data = quiz_service.generate_quiz(
        topic=topic,
        intelligence_level=course_intelligence_level
    )
    
    print(f"=== QUIZ GENERATION DEBUG ===")
    print(f"Topic: {request.topic}")
    print(f"Generated quiz_data: {quiz_data}")
    print(f"Quiz ID: {quiz_data.get('quiz_id')}")
    print(f"Quiz ID type: {type(quiz_data.get('quiz_id'))}")
    print(f"Questions count: {len(quiz_data.get('questions', []))}")
    
    # Ensure quiz_id is an integer
    if not quiz_data.get('quiz_id'):
        print("ERROR: No quiz_id generated! Creating fallback quiz_id")
        quiz_data['quiz_id'] = random.randint(1000, 9999)
    
    # Ensure quiz_id is an integer
    quiz_data['quiz_id'] = int(quiz_data['quiz_id'])
    print(f"Final quiz_id: {quiz_data['quiz_id']} (type: {type(quiz_data['quiz_id'])})")
    
    # Store the quiz data for later retrieval during submission
    quiz_store[quiz_data["quiz_id"]] = quiz_data
    print(f"Stored quiz {quiz_data['quiz_id']} in quiz_store. Total stored: {len(quiz_store)}")
    
    return QuizResponse(
        quiz_id=quiz_data["quiz_id"],
        questions=quiz_data["questions"],
        topic=quiz_data.get("topic", topic)
    )

@router.post("/submit", response_model=QuizResult)
def submit_quiz(
    submission: QuizSubmission,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Submit quiz answers and get results"""
    print(f"=== QUIZ SUBMISSION DEBUG ===")
    print(f"Quiz ID: {submission.quiz_id}")
    print(f"Quiz ID type: {type(submission.quiz_id)}")
    print(f"Answers: {submission.answers}")
    print(f"Answers type: {type(submission.answers)}")
    print(f"Answers keys: {list(submission.answers.keys()) if submission.answers else 'None'}")
    print(f"Quiz store contents: {list(quiz_store.keys())}")
    print(f"Quiz store types: {[type(k) for k in quiz_store.keys()]}")
    
    user = auth_service.get_current_user(db, credentials.credentials)
    print(f"User: {user.id}, Intelligence level: {user.intelligence_level}")
    
    # Ensure quiz_id is an integer for lookup
    lookup_quiz_id = int(submission.quiz_id)
    print(f"Looking up quiz with ID: {lookup_quiz_id} (type: {type(lookup_quiz_id)})")
    
    # Retrieve the actual quiz data that was generated
    quiz_data = quiz_store.get(lookup_quiz_id)
    print(f"Quiz data found: {quiz_data is not None}")
    
    if not quiz_data:
        # If quiz not found, return error
        print(f"Quiz {submission.quiz_id} not found in store")
        raise HTTPException(status_code=404, detail="Quiz not found. Please generate a new quiz.")
    
    print(f"Quiz data: {quiz_data}")
    
    # Grade the actual quiz
    try:
        result = quiz_service.grade_quiz(quiz_data, submission.answers)
        print(f"Grading result: {result}")
    except Exception as e:
        print(f"Error grading quiz: {e}")
        raise HTTPException(status_code=500, detail=f"Error grading quiz: {str(e)}")
    
    # Save quiz attempt to database
    try:
        quiz_attempt = QuizAttempt(
            user_id=user.id,
            topic=quiz_data.get("topic", "unknown"),
            score=result["score"],
            total_questions=result["total_questions"],
            correct_answers=result["correct_answers"],
            intelligence_level=result["intelligence_level"]
        )
        db.add(quiz_attempt)
        db.flush()  # Get the ID
        
        # Save individual questions
        for graded_q in result["graded_questions"]:
            quiz_question = QuizQuestion(
                quiz_attempt_id=quiz_attempt.id,
                question=graded_q["question"],
                correct_answer=graded_q["correct_answer"],
                user_answer=graded_q["user_answer"],
                is_correct=graded_q["is_correct"]
            )
            db.add(quiz_question)
        
        # Update course-specific performance
        course_perf = CoursePerformanceService.update_course_performance(
            db, user.id, quiz_data.get("topic", "unknown"), result["score"]
        )
        print(f"Updated course performance for {course_perf.course}: {course_perf.intelligence_level} (avg: {course_perf.average_score:.2f})")
        
        # Overall intelligence level is automatically updated in update_course_performance
        # Refresh user to get updated intelligence level
        db.refresh(user)
        print(f"Updated overall intelligence level: {user.intelligence_level}")
        
        db.commit()
        print("Database operations completed successfully")
    except Exception as e:
        print(f"Database error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    
    # Clean up the stored quiz data
    if lookup_quiz_id in quiz_store:
        del quiz_store[lookup_quiz_id]
        print(f"Cleaned up quiz {lookup_quiz_id} from store")
    else:
        print(f"Warning: Quiz {lookup_quiz_id} not found in store for cleanup")
    
    print(f"Quiz submission completed successfully")
    return QuizResult(
        score=result["score"],
        total_questions=result["total_questions"],
        correct_answers=result["correct_answers"],
        intelligence_level=result["intelligence_level"],
        new_intelligence_level=result["new_intelligence_level"]
    )

@router.get("/test")
def test_endpoint():
    """Test endpoint to verify backend is working"""
    return {"message": "Backend is working!", "quiz_store_size": len(quiz_store)}

@router.get("/test-generate")
def test_quiz_generation():
    """Test endpoint to verify quiz generation works without authentication"""
    try:
        print("=== TESTING QUIZ GENERATION ===")
        quiz_data = quiz_service.generate_quiz(
            topic="Physics",
            intelligence_level="beginner"
        )
        print(f"Test quiz generated: {quiz_data}")
        return {
            "message": "Quiz generation test successful!",
            "quiz_data": quiz_data,
            "quiz_store_size": len(quiz_store)
        }
    except Exception as e:
        print(f"Test quiz generation failed: {e}")
        return {"error": str(e), "quiz_store_size": len(quiz_store)}

@router.get("/history")
def get_quiz_history(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
    limit: int = 10
):
    """Get user's quiz history"""
    user = auth_service.get_current_user(db, credentials.credentials)
    
    history = db.query(QuizAttempt).filter(
        QuizAttempt.user_id == user.id
    ).order_by(QuizAttempt.created_at.desc()).limit(limit).all()
    
    return history

@router.get("/course-performance")
def get_course_performance(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Get user's performance across all courses"""
    user = auth_service.get_current_user(db, credentials.credentials)
    
    performance = CoursePerformanceService.get_all_course_performance(db, user.id)
    
    return {
        "user_id": user.id,
        "course_performance": performance,
        "overall_intelligence_level": user.intelligence_level
    }

@router.get("/recommended-topics/{course}")
def get_recommended_topics(
    course: str,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Get recommended topics for a specific course based on user's performance"""
    user = auth_service.get_current_user(db, credentials.credentials)
    
    if course not in CoursePerformanceService.COURSE_MAPPINGS:
        raise HTTPException(status_code=400, detail=f"Invalid course: {course}")
    
    recommended_topics = CoursePerformanceService.get_recommended_topics(db, user.id, course)
    course_perf = CoursePerformanceService.get_all_course_performance(db, user.id).get(course, {})
    
    return {
        "course": course,
        "recommended_topics": recommended_topics,
        "performance": course_perf,
        "all_topics": CoursePerformanceService.COURSE_MAPPINGS[course]
    }

@router.get("/topics")
def get_quiz_topics(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Get available quiz topics based on user's search history and course performance"""
    user = auth_service.get_current_user(db, credentials.credentials)
    
    favorite_topics = get_favorite_topics(db, user.id)
    
    # Add some default topics if user has no history
    if not favorite_topics:
        favorite_topics = ["science", "technology", "engineering", "mathematics"]
    
    # Get course performance to show current levels
    course_performance = CoursePerformanceService.get_all_course_performance(db, user.id)
    
    return {
        "favorite_topics": favorite_topics,
        "all_topics": ["science", "technology", "engineering", "mathematics", "astronomy", "geology"],
        "course_performance": course_performance
    }

@router.post("/initial/generate", response_model=QuizResponse)
def generate_initial_quiz(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Generate initial quiz with 16 questions (4 per subject) for new users"""
    try:
        user = auth_service.get_current_user(db, credentials.credentials)
        
        # Generate 4 questions for each subject
        subjects = {
            'mathematics': 'Mathematics',
            'science': 'Science',
            'technology': 'Technology',
            'engineering': 'Engineering'
        }
        
        all_questions = []
        question_id = 1
        
        # Generate questions for each subject
        for course, subject_name in subjects.items():
            # Generate questions for this subject (aim for 4 questions)
            questions_needed = 4
            questions_added = 0
            max_attempts = 10  # Prevent infinite loops
            
            while questions_added < questions_needed and len(all_questions) < 16 and max_attempts > 0:
                max_attempts -= 1
                try:
                    # Use intermediate level for initial assessment
                    quiz_data = quiz_service.generate_quiz(
                        topic=subject_name,
                        intelligence_level="intermediate"
                    )
                    
                    # Extract questions and update IDs
                    if quiz_data.get("questions"):
                        for q in quiz_data["questions"]:
                            if questions_added >= questions_needed or len(all_questions) >= 16:
                                break
                            # Validate question has required fields
                            if not q.get("options") or not isinstance(q.get("options"), list) or len(q.get("options", [])) == 0:
                                print(f"Warning: Question missing options, skipping: {q}")
                                continue
                            q["id"] = question_id
                            q["subject"] = course
                            all_questions.append(q)
                            question_id += 1
                            questions_added += 1
                except Exception as e:
                    print(f"Error generating questions for {subject_name}: {e}")
                    # Continue to next attempt
                    continue
        
        # If we don't have enough questions, generate more generic ones
        while len(all_questions) < 16:
            try:
                quiz_data = quiz_service.generate_quiz(
                    topic="General STEM",
                    intelligence_level="intermediate"
                )
                if quiz_data.get("questions"):
                    for q in quiz_data["questions"]:
                        if len(all_questions) >= 16:
                            break
                        # Validate question has required fields
                        if not q.get("options") or not isinstance(q.get("options"), list) or len(q.get("options", [])) == 0:
                            print(f"Warning: Fallback question missing options, skipping: {q}")
                            continue
                        q["id"] = question_id
                        if "subject" not in q:
                            # Assign to a subject if not already assigned
                            subjects_list = list(subjects.keys())
                            q["subject"] = subjects_list[len(all_questions) % len(subjects_list)]
                        all_questions.append(q)
                        question_id += 1
                else:
                    break  # If no questions generated, break to avoid infinite loop
            except Exception as e:
                print(f"Error generating fallback questions: {e}")
                break
        
        # Ensure we have at least some questions
        if len(all_questions) == 0:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate quiz questions. Please try again."
            )
        
        # Validate all questions have options before returning
        validated_questions = []
        for q in all_questions[:16]:
            if q.get("options") and isinstance(q.get("options"), list) and len(q.get("options", [])) > 0:
                validated_questions.append(q)
            else:
                print(f"Warning: Skipping question without valid options: {q.get('question', 'Unknown')}")
        
        if len(validated_questions) == 0:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate valid quiz questions with options. Please try again."
            )
        
        # Log final questions for debugging
        print(f"Generated {len(validated_questions)} valid questions for initial quiz")
        for i, q in enumerate(validated_questions[:3]):  # Log first 3 as sample
            print(f"  Question {i+1}: {q.get('question', 'N/A')[:50]}... Options: {len(q.get('options', []))}")
        
        quiz_id = random.randint(10000, 99999)
        quiz_store[quiz_id] = {
            "quiz_id": quiz_id,
            "topic": "Initial Assessment",
            "intelligence_level": "intermediate",
            "questions": validated_questions,
            "is_initial": True
        }
        
        # Ensure questions are properly formatted for the schema
        formatted_questions = []
        for q in validated_questions:
            formatted_q = {
                "id": q.get("id"),
                "question": q.get("question", ""),
                "options": q.get("options", []),
                "correct_answer": q.get("correct_answer", "A"),
                "explanation": q.get("explanation", ""),
                "subject": q.get("subject")
            }
            # Validate options are not empty
            if formatted_q["options"] and len(formatted_q["options"]) > 0:
                formatted_questions.append(formatted_q)
            else:
                print(f"Warning: Question {q.get('id')} has empty options, skipping")
        
        if len(formatted_questions) == 0:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate valid quiz questions with options. Please try again."
            )
        
        return QuizResponse(
            quiz_id=quiz_id,
            questions=formatted_questions,
            topic="Initial Assessment"
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in generate_initial_quiz: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate initial quiz: {str(e)}"
        )

@router.post("/initial/submit", response_model=QuizResult)
def submit_initial_quiz(
    submission: QuizSubmission,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Submit initial quiz and set intelligence levels for each subject"""
    user = auth_service.get_current_user(db, credentials.credentials)
    
    lookup_quiz_id = int(submission.quiz_id)
    quiz_data = quiz_store.get(lookup_quiz_id)
    
    if not quiz_data or not quiz_data.get("is_initial"):
        raise HTTPException(status_code=404, detail="Initial quiz not found")
    
    # Grade the quiz
    result = quiz_service.grade_quiz(quiz_data, submission.answers)
    
    # Group questions by subject and calculate scores per subject
    subject_scores = {}
    subject_questions = {}
    
    for question in quiz_data["questions"]:
        subject = question.get("subject", "unknown")
        if subject not in subject_scores:
            subject_scores[subject] = {"correct": 0, "total": 0}
            subject_questions[subject] = []
        subject_questions[subject].append(question["id"])
        subject_scores[subject]["total"] += 1
        
        # Check if answer is correct
        user_answer = submission.answers.get(question["id"], "")
        # Normalize answer - extract letter if it's a full option string
        if user_answer and len(user_answer) > 1:
            # Extract letter from option string like "A. Option text"
            if '.' in user_answer:
                user_answer = user_answer.split('.')[0].strip()
        # Compare with correct answer (should be just "A", "B", "C", or "D")
        correct_answer = str(question.get("correct_answer", "")).strip().upper()
        user_answer = str(user_answer).strip().upper()
        if user_answer == correct_answer:
            subject_scores[subject]["correct"] += 1
    
    # Calculate intelligence level for each subject
    subject_intelligence = {}
    for subject, scores in subject_scores.items():
        if scores["total"] > 0:
            subject_score = scores["correct"] / scores["total"]
            if subject_score >= 0.9:
                level = settings.ADVANCED
            elif subject_score >= 0.7:
                level = settings.INTERMEDIATE
            else:
                level = settings.BEGINNER
            subject_intelligence[subject] = level
            
            # Update course performance for each subject
            # This will also update the overall intelligence level
            CoursePerformanceService.update_course_performance(
                db, user.id, subject, subject_score
            )
    
    # Refresh user to get updated overall intelligence level
    db.refresh(user)
    print(f"Updated overall intelligence level after initial quiz: {user.intelligence_level}")
    
    # Save quiz attempts for each subject
    try:
        for subject, scores in subject_scores.items():
            if scores["total"] > 0:
                subject_score = scores["correct"] / scores["total"]
                quiz_attempt = QuizAttempt(
                    user_id=user.id,
                    topic=subject,
                    score=subject_score,
                    total_questions=scores["total"],
                    correct_answers=scores["correct"],
                    intelligence_level=subject_intelligence.get(subject, settings.INTERMEDIATE)
                )
                db.add(quiz_attempt)
                db.flush()
                
                # Save individual questions
                for q_id in subject_questions[subject]:
                    question = next((q for q in quiz_data["questions"] if q["id"] == q_id), None)
                    if question:
                        user_answer = submission.answers.get(q_id, "")
                        quiz_question = QuizQuestion(
                            quiz_attempt_id=quiz_attempt.id,
                            question=question["question"],
                            correct_answer=question["correct_answer"],
                            user_answer=user_answer,
                            is_correct=user_answer == question["correct_answer"]
                        )
                        db.add(quiz_question)
        
        # Mark initial quiz as completed
        user.initial_quiz_completed = True
        db.commit()
        
        # Clean up quiz store
        if lookup_quiz_id in quiz_store:
            del quiz_store[lookup_quiz_id]
            
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")
    
    return QuizResult(
        score=result["score"],
        total_questions=result["total_questions"],
        correct_answers=result["correct_answers"],
        intelligence_level="completed",
        new_intelligence_level="completed"
    )

@router.get("/initial/status")
def get_initial_quiz_status(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    """Check if user has completed initial quiz"""
    user = auth_service.get_current_user(db, credentials.credentials)
    return {"initial_quiz_completed": user.initial_quiz_completed} 