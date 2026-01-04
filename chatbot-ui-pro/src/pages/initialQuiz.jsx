import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';

const API_BASE = 'http://127.0.0.1:8000';

const InitialQuiz = () => {
  const [questions, setQuestions] = useState([]);
  const [quizId, setQuizId] = useState(null);
  const [selections, setSelections] = useState({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const token = localStorage.getItem('token');
  const navigate = useNavigate();

  const authHeaders = token ? { Authorization: `Bearer ${token}` } : {};

  useEffect(() => {
    if (!token) {
      navigate('/login');
      return;
    }
    checkQuizStatus();
  }, [token, navigate]);

  const checkQuizStatus = async () => {
    try {
      // First check if backend is accessible
      const healthCheck = await fetch(`${API_BASE}/health`, {
        method: 'GET',
      });
      
      if (!healthCheck.ok) {
        setError('Backend server is not responding. Please make sure the backend is running.');
        setLoading(false);
        return;
      }
      
      const res = await fetch(`${API_BASE}/quiz/initial/status`, {
        headers: authHeaders,
      });
      
      if (res.status === 401) {
        // Token expired, redirect to login
        localStorage.removeItem('token');
        localStorage.removeItem('currentUser');
        navigate('/login');
        return;
      }
      
      if (res.ok) {
        const data = await res.json();
        // Allow retaking - don't redirect if already completed
        // User can retake from profile
      }
      generateQuiz();
    } catch (e) {
      console.error('Failed to check quiz status:', e);
      if (e.message && e.message.includes('fetch')) {
        setError('Cannot connect to backend server. Please make sure the backend is running on http://127.0.0.1:8000');
        setLoading(false);
      } else {
        generateQuiz();
      }
    }
  };

  const generateQuiz = async () => {
    try {
      setLoading(true);
      setError('');
      const res = await fetch(`${API_BASE}/quiz/initial/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders },
      });
      
      if (!res.ok) {
        let errorText = '';
        try {
          const errorData = await res.json();
          errorText = errorData.detail || errorData.message || `Status ${res.status}`;
        } catch {
          errorText = await res.text() || `Status ${res.status}`;
        }
        setError(`Failed to generate quiz: ${errorText}`);
        setLoading(false);
        return;
      }
      
      const data = await res.json();
      
      console.log('Quiz data received:', data);
      console.log('Questions:', data.questions);
      
      if (!data.questions || data.questions.length === 0) {
        setError('No questions generated. Please try again.');
        setLoading(false);
        return;
      }
      
      // Validate and log each question structure
      const validatedQuestions = data.questions.map((q, idx) => {
        console.log(`Question ${idx + 1}:`, q);
        console.log(`  - Has options?`, !!q.options);
        console.log(`  - Options type:`, typeof q.options);
        console.log(`  - Options is array?`, Array.isArray(q.options));
        console.log(`  - Options length:`, q.options ? q.options.length : 0);
        
        if (!q.options || !Array.isArray(q.options) || q.options.length === 0) {
          console.error(`Question ${idx + 1} has invalid options:`, q);
        }
        return q;
      });
      
      setQuizId(data.quiz_id);
      setQuestions(validatedQuestions);
    } catch (e) {
      console.error('Quiz generation error:', e);
      setError(`Failed to generate quiz: ${e.message || 'Network error. Please check if the backend is running.'}`);
    } finally {
      setLoading(false);
    }
  };

  const handleOptionClick = (questionId, answer) => {
    // Ensure questionId is a valid number
    const id = typeof questionId === 'number' ? questionId : parseInt(questionId);
    if (isNaN(id)) {
      console.error('Invalid question ID:', questionId);
      return;
    }
    
    setSelections(prev => ({
      ...prev,
      [id]: answer
    }));
  };

  const handleNext = () => {
    if (currentQuestionIndex < questions.length - 1) {
      setCurrentQuestionIndex(currentQuestionIndex + 1);
    }
  };

  const handlePrevious = () => {
    if (currentQuestionIndex > 0) {
      setCurrentQuestionIndex(currentQuestionIndex - 1);
    }
  };

  const submitQuiz = async () => {
    // Filter out invalid selections and count valid answers
    const validSelections = {};
    Object.keys(selections).forEach(key => {
      const questionId = parseInt(key);
      if (!isNaN(questionId) && selections[key] && selections[key].trim()) {
        validSelections[questionId] = selections[key];
      }
    });

    if (Object.keys(validSelections).length < questions.length) {
      setError(`Please answer all questions before submitting. (${Object.keys(validSelections).length}/${questions.length} answered)`);
      return;
    }

    setSubmitting(true);
    setError('');

    try {
      // Ensure all question IDs are valid integers and extract answer letter
      const answersForBackend = {};
      questions.forEach(q => {
        const questionId = q.id;
        if (questionId && !isNaN(questionId) && validSelections[questionId]) {
          const selectedAnswer = validSelections[questionId];
          // Extract the letter (A, B, C, D) from the option string
          // Options are formatted like "A. Option text" or just "A"
          let answerLetter = selectedAnswer.trim();
          if (answerLetter.length > 1 && answerLetter.includes('.')) {
            // Extract just the letter before the dot
            answerLetter = answerLetter.split('.')[0].trim();
          }
          // Ensure it's a single letter
          if (answerLetter.length === 1 && /^[A-D]$/i.test(answerLetter)) {
            answersForBackend[questionId] = answerLetter.toUpperCase();
          } else {
            console.warn(`Invalid answer format for question ${questionId}: ${selectedAnswer}`);
          }
        }
      });

      console.log('Submitting answers:', answersForBackend);
      console.log('Question IDs:', questions.map(q => q.id));
      console.log('Number of answers:', Object.keys(answersForBackend).length);

      const res = await fetch(`${API_BASE}/quiz/initial/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...authHeaders },
        body: JSON.stringify({
          quiz_id: quizId,
          answers: answersForBackend
        }),
      });

      if (!res.ok) {
        const errorText = await res.text();
        setError(`Failed to submit quiz (${res.status}): ${errorText}`);
        return;
      }

      const data = await res.json();
      setResult(data);
    } catch (e) {
      console.error('Submit error:', e);
      setError(`Failed to submit quiz: ${e.message}`);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-200 to-pink-200">
        <div className="text-center">
          <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-blue-500 mx-auto mb-4"></div>
          <p className="text-lg text-gray-700">Generating your assessment quiz...</p>
        </div>
      </div>
    );
  }

  if (result) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-200 to-pink-200">
        <motion.div
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          className="bg-white p-8 rounded-xl shadow-lg w-full max-w-2xl text-center"
        >
          <div className="text-6xl mb-4">🎉</div>
          <h2 className="text-3xl font-bold mb-4 text-gray-800">Assessment Complete!</h2>
          <p className="text-lg text-gray-600 mb-6">
            Your intelligence levels have been determined for each subject.
          </p>
          <div className="bg-gradient-to-r from-green-500 to-blue-500 text-white p-4 rounded-lg mb-6">
            <p className="text-2xl font-bold">
              Score: {result.correct_answers} / {result.total_questions}
            </p>
            <p className="text-lg">
              ({((result.score) * 100).toFixed(0)}%)
            </p>
          </div>
          <button
            onClick={() => {
              // Reload to update quiz status
              window.location.href = '/';
            }}
            className="px-8 py-3 bg-gradient-to-r from-blue-500 to-pink-500 text-white font-semibold rounded-lg hover:scale-105 transition"
          >
            Start Using Chatbot
          </button>
        </motion.div>
      </div>
    );
  }

  if (error && !questions.length) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-blue-200 to-pink-200">
        <div className="bg-white p-8 rounded-xl shadow-lg w-full max-w-md text-center">
          <div className="text-red-500 text-6xl mb-4">⚠️</div>
          <h2 className="text-2xl font-bold mb-4 text-gray-800">Error</h2>
          <p className="text-red-600 mb-6">{error}</p>
          <button
            onClick={generateQuiz}
            className="px-6 py-3 bg-blue-500 text-white rounded-lg hover:bg-blue-600 transition"
          >
            Try Again
          </button>
        </div>
      </div>
    );
  }

  const currentQuestion = questions[currentQuestionIndex];
  const progress = ((currentQuestionIndex + 1) / questions.length) * 100;
  
  // Count only valid answers (filter out NaN keys and empty values)
  const answeredCount = Object.keys(selections).filter(key => {
    const questionId = parseInt(key);
    return !isNaN(questionId) && selections[key] && selections[key].trim();
  }).length;

  // Debug: Log question structure
  if (currentQuestion) {
    console.log('Current question:', currentQuestion);
    console.log('Question options:', currentQuestion.options);
    console.log('Options type:', typeof currentQuestion.options);
    console.log('Is array?', Array.isArray(currentQuestion.options));
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-200 to-pink-200 py-8">
      <div className="max-w-4xl mx-auto px-4">
        <motion.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className="bg-white rounded-xl shadow-lg p-6"
        >
          {/* Header */}
          <div className="mb-6">
            <h1 className="text-3xl font-bold text-gray-800 mb-2">Initial Assessment Quiz</h1>
            <p className="text-gray-600">
              Answer 16 questions (4 per subject) to determine your intelligence level for each course.
            </p>
            <div className="mt-4 flex items-center justify-between">
              <div className="text-sm text-gray-600">
                Progress: {currentQuestionIndex + 1} / {questions.length}
              </div>
              <div className="text-sm text-gray-600">
                Answered: {answeredCount} / {questions.length}
              </div>
            </div>
            <div className="mt-2 w-full bg-gray-200 rounded-full h-2">
              <div
                className="bg-gradient-to-r from-blue-500 to-pink-500 h-2 rounded-full transition-all duration-300"
                style={{ width: `${progress}%` }}
              ></div>
            </div>
          </div>

          {/* Question */}
          {currentQuestion && (
            <div className="mb-6">
              <div className="mb-4">
                <span className="bg-blue-100 text-blue-800 px-3 py-1 rounded-full text-sm font-semibold">
                  Question {currentQuestionIndex + 1}
                </span>
                {currentQuestion.subject && (
                  <span className="ml-2 bg-purple-100 text-purple-800 px-3 py-1 rounded-full text-sm font-semibold capitalize">
                    {currentQuestion.subject}
                  </span>
                )}
              </div>
              <h3 className="text-xl font-semibold text-gray-800 mb-4">
                {currentQuestion.question}
              </h3>
              <div className="space-y-3">
                {currentQuestion.options && Array.isArray(currentQuestion.options) && currentQuestion.options.length > 0 ? (
                  currentQuestion.options.map((option, idx) => {
                    // Ensure option is a string and not empty
                    const optionText = option && typeof option === 'string' && option.trim() 
                      ? option.trim() 
                      : `Option ${String.fromCharCode(65 + idx)}`;
                    const isSelected = selections[currentQuestion.id] === option || selections[currentQuestion.id] === optionText;
                    return (
                      <button
                        key={idx}
                        onClick={() => handleOptionClick(currentQuestion.id, option || optionText)}
                        className={`w-full text-left p-4 rounded-lg border-2 transition-all ${
                          isSelected
                            ? 'border-blue-500 bg-blue-50'
                            : 'border-gray-200 hover:border-gray-300'
                        }`}
                      >
                        <span className="font-medium text-gray-800">{optionText}</span>
                      </button>
                    );
                  })
                ) : (
                  <div className="p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
                    <p className="text-yellow-800">No options available for this question. Please refresh the quiz.</p>
                    <p className="text-xs text-yellow-600 mt-2">
                      Debug: options = {JSON.stringify(currentQuestion.options)}
                    </p>
                    <button
                      onClick={generateQuiz}
                      className="mt-2 px-4 py-2 bg-yellow-500 text-white rounded-lg hover:bg-yellow-600"
                    >
                      Regenerate Quiz
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* Navigation */}
          <div className="flex justify-between items-center">
            <button
              onClick={handlePrevious}
              disabled={currentQuestionIndex === 0}
              className={`px-6 py-2 rounded-lg font-semibold transition ${
                currentQuestionIndex === 0
                  ? 'bg-gray-200 text-gray-400 cursor-not-allowed'
                  : 'bg-gray-500 text-white hover:bg-gray-600'
              }`}
            >
              Previous
            </button>

            {currentQuestionIndex === questions.length - 1 ? (
              <button
                onClick={submitQuiz}
                disabled={submitting || answeredCount < questions.length}
                className={`px-8 py-3 rounded-lg font-semibold transition ${
                  submitting || answeredCount < questions.length
                    ? 'bg-gray-300 text-gray-500 cursor-not-allowed'
                    : 'bg-gradient-to-r from-green-500 to-blue-500 text-white hover:scale-105'
                }`}
              >
                {submitting ? 'Submitting...' : 'Submit Quiz'}
              </button>
            ) : (
              <button
                onClick={handleNext}
                className="px-6 py-2 bg-gradient-to-r from-blue-500 to-pink-500 text-white rounded-lg font-semibold hover:scale-105 transition"
              >
                Next
              </button>
            )}
          </div>

          {error && (
            <div className="mt-4 p-3 bg-red-100 border border-red-400 text-red-700 rounded-lg">
              {error}
            </div>
          )}
        </motion.div>
      </div>
    </div>
  );
};

export default InitialQuiz;

