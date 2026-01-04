from sqlalchemy.orm import Session
from app.models import CoursePerformance, QuizAttempt
from app.core.config import settings
from typing import Dict, Optional
import math

class CoursePerformanceService:
    
    # Define course mappings
    COURSE_MAPPINGS = {
        'science': ['Physics', 'Chemistry', 'Biology', 'Astronomy', 'Geology'],
        'technology': ['Computer Science', 'Programming', 'Web Development', 'Artificial Intelligence', 'Cybersecurity'],
        'engineering': ['Civil Engineering', 'Mechanical Engineering', 'Electrical Engineering', 'Chemical Engineering', 'Aerospace Engineering'],
        'mathematics': ['Algebra', 'Geometry', 'Calculus', 'Statistics', 'Trigonometry']
    }
    
    @staticmethod
    def get_course_from_topic(topic: str) -> str:
        """Determine which course a topic belongs to"""
        topic_lower = topic.lower()
        
        for course, topics in CoursePerformanceService.COURSE_MAPPINGS.items():
            for course_topic in topics:
                if course_topic.lower() in topic_lower or topic_lower in course_topic.lower():
                    return course
        
        # Default mapping for custom topics
        if any(word in topic_lower for word in ['physics', 'chemistry', 'biology', 'astronomy', 'geology']):
            return 'science'
        elif any(word in topic_lower for word in ['computer', 'programming', 'web', 'ai', 'cyber']):
            return 'technology'
        elif any(word in topic_lower for word in ['engineering', 'mechanical', 'electrical', 'chemical', 'aero']):
            return 'engineering'
        elif any(word in topic_lower for word in ['algebra', 'geometry', 'calculus', 'statistics', 'trigonometry', 'math']):
            return 'mathematics'
        
        return 'science'  # Default fallback
    
    @staticmethod
    def calculate_intelligence_level(average_score: float) -> str:
        """Calculate intelligence level based on average score"""
        if average_score >= 0.9:
            return settings.ADVANCED
        elif average_score >= 0.7:
            return settings.INTERMEDIATE
        else:
            return settings.BEGINNER
    
    @staticmethod
    def calculate_overall_intelligence_level(db: Session, user_id: int) -> str:
        """Calculate overall intelligence level as average of all course intelligence levels"""
        from app.models import User
        
        # Get all course performances for the user
        performances = db.query(CoursePerformance).filter(
            CoursePerformance.user_id == user_id
        ).all()
        
        if not performances:
            return settings.INTERMEDIATE
        
        # Map intelligence levels to numeric values
        level_values = {
            settings.BEGINNER: 1,
            settings.INTERMEDIATE: 2,
            settings.ADVANCED: 3
        }
        
        # Calculate average numeric value
        total_value = 0
        count = 0
        for perf in performances:
            level = perf.intelligence_level
            if level in level_values:
                total_value += level_values[level]
                count += 1
        
        if count == 0:
            return settings.INTERMEDIATE
        
        average_value = total_value / count
        
        # Convert back to intelligence level
        # If average is >= 2.5, it's advanced
        # If average is >= 1.5, it's intermediate
        # Otherwise, it's beginner
        if average_value >= 2.5:
            return settings.ADVANCED
        elif average_value >= 1.5:
            return settings.INTERMEDIATE
        else:
            return settings.BEGINNER
    
    @staticmethod
    def update_user_overall_intelligence_level(db: Session, user_id: int) -> str:
        """Update user's overall intelligence level based on all course performances"""
        from app.models import User
        
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            return settings.INTERMEDIATE
        
        overall_level = CoursePerformanceService.calculate_overall_intelligence_level(db, user_id)
        user.intelligence_level = overall_level
        db.flush()
        
        return overall_level
    
    @staticmethod
    def update_course_performance(db: Session, user_id: int, topic: str, score: float) -> CoursePerformance:
        """Update course performance for a user after a quiz attempt
        Uses average of last 5 quizzes for intelligence level calculation"""
        course = CoursePerformanceService.get_course_from_topic(topic)
        
        # Get last 5 quiz attempts for this course
        # Map course to topics that belong to it
        course_topics = CoursePerformanceService.COURSE_MAPPINGS.get(course, [])
        # Get attempts where topic matches any of the course topics
        recent_attempts = db.query(QuizAttempt).filter(
            QuizAttempt.user_id == user_id
        ).order_by(QuizAttempt.created_at.desc()).all()
        
        # Filter by course
        course_attempts = []
        for attempt in recent_attempts:
            topic_lower = attempt.topic.lower() if attempt.topic else ""
            if any(ct.lower() in topic_lower or topic_lower in ct.lower() for ct in course_topics) or \
               CoursePerformanceService.get_course_from_topic(attempt.topic or "") == course:
                course_attempts.append(attempt)
                if len(course_attempts) >= 5:
                    break
        
        # Calculate average of last 5 quizzes (or all if less than 5)
        if course_attempts:
            scores = [attempt.score for attempt in course_attempts]
            # Add current score
            scores.append(score)
            # Take last 5 scores
            recent_scores = scores[:5]
            average_score = sum(recent_scores) / len(recent_scores)
        else:
            average_score = score
        
        # Get or create course performance record
        course_perf = db.query(CoursePerformance).filter(
            CoursePerformance.user_id == user_id,
            CoursePerformance.course == course
        ).first()
        
        if not course_perf:
            course_perf = CoursePerformance(
                user_id=user_id,
                course=course,
                average_score=average_score,
                total_attempts=1,
                intelligence_level=CoursePerformanceService.calculate_intelligence_level(average_score)
            )
            db.add(course_perf)
        else:
            # Update existing record - use average of last 5 for intelligence level
            course_perf.total_attempts += 1
            # Keep overall average for display, but use recent average for intelligence level
            total_score = course_perf.average_score * (course_perf.total_attempts - 1) + score
            course_perf.average_score = total_score / course_perf.total_attempts
            # Intelligence level based on average of last 5 quizzes
            course_perf.intelligence_level = CoursePerformanceService.calculate_intelligence_level(average_score)
        
        db.flush()
        
        # Update user's overall intelligence level based on average of all courses
        CoursePerformanceService.update_user_overall_intelligence_level(db, user_id)
        
        return course_perf
    
    @staticmethod
    def get_course_intelligence_level(db: Session, user_id: int, topic: str) -> str:
        """Get the intelligence level for a specific course/topic"""
        course = CoursePerformanceService.get_course_from_topic(topic)
        
        course_perf = db.query(CoursePerformance).filter(
            CoursePerformance.user_id == user_id,
            CoursePerformance.course == course
        ).first()
        
        if course_perf:
            return course_perf.intelligence_level
        
        # Return default level if no performance data exists
        return settings.INTERMEDIATE
    
    @staticmethod
    def get_all_course_performance(db: Session, user_id: int) -> Dict[str, Dict]:
        """Get performance data for all courses for a user"""
        performances = db.query(CoursePerformance).filter(
            CoursePerformance.user_id == user_id
        ).all()
        
        result = {}
        for perf in performances:
            result[perf.course] = {
                'average_score': perf.average_score,
                'total_attempts': perf.total_attempts,
                'intelligence_level': perf.intelligence_level,
                'last_updated': perf.last_updated
            }
        
        # Add default values for courses with no performance data
        for course in CoursePerformanceService.COURSE_MAPPINGS.keys():
            if course not in result:
                result[course] = {
                    'average_score': 0.0,
                    'total_attempts': 0,
                    'intelligence_level': settings.INTERMEDIATE,
                    'last_updated': None
                }
        
        return result
    
    @staticmethod
    def get_recommended_topics(db: Session, user_id: int, course: str) -> list:
        """Get recommended topics based on user's performance in a course"""
        course_perf = db.query(CoursePerformance).filter(
            CoursePerformance.user_id == user_id,
            CoursePerformance.course == course
        ).first()
        
        if not course_perf or course_perf.total_attempts < 3:
            # Not enough data, return basic topics
            return CoursePerformanceService.COURSE_MAPPINGS.get(course, [])[:3]
        
        # Return topics based on performance level
        if course_perf.intelligence_level == settings.ADVANCED:
            return CoursePerformanceService.COURSE_MAPPINGS.get(course, [])[-2:]  # More advanced topics
        elif course_perf.intelligence_level == settings.INTERMEDIATE:
            return CoursePerformanceService.COURSE_MAPPINGS.get(course, [])[1:4]  # Middle topics
        else:
            return CoursePerformanceService.COURSE_MAPPINGS.get(course, [])[:3]  # Basic topics
