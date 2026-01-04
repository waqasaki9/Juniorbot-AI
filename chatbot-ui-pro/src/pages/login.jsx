import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';

const API_BASE = 'http://127.0.0.1:8000';

const Login = () => {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [error, setError] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    const savedEmail = localStorage.getItem('rememberEmail');
    if (savedEmail) {
      setEmail(savedEmail);
      setRememberMe(true);
    }
  }, []);

  const handleLogin = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const trimmedEmail = email.trim();
      // /auth/login expects email and password as form/query params; send as form data
      const params = new URLSearchParams({ email: trimmedEmail, password });
      const res = await fetch(`${API_BASE}/auth/login?${params.toString()}`, {
        method: 'POST'
      });
      if (!res.ok) {
        let msg = `Login failed (${res.status})`;
        try {
          const err = await res.json();
          if (typeof err.detail === 'string') {
            msg = err.detail;
          } else if (Array.isArray(err.detail)) {
            msg = err.detail.map((d) => d.msg || JSON.stringify(d)).join(', ');
          }
        } catch {
          /* ignore */
        }
        throw new Error(msg);
      }
      const data = await res.json();
      const token = data.access_token;
      if (!token) throw new Error('No token received');

      localStorage.setItem('token', token);
      localStorage.setItem('currentUser', trimmedEmail);
      localStorage.removeItem('questionCount');

      if (rememberMe) {
        localStorage.setItem('rememberEmail', trimmedEmail);
      } else {
        localStorage.removeItem('rememberEmail');
      }

      // Reload to ensure App component validates the new token
      window.location.href = '/';
    } catch (err) {
      setError(err.message || 'Invalid username or password');
      console.error('Login error:', err);
    }
  };

  return (
    <div className="flex items-center justify-center h-screen bg-gradient-to-br from-pink-200 to-blue-200">
      <div className="bg-white p-8 rounded-xl shadow-md w-full max-w-md text-center">
        <h2 className="text-2xl font-bold mb-6 text-black">Login</h2>

        {error && <div className="text-red-500 font-medium mb-4">{error}</div>}

        <form className="space-y-4" onSubmit={handleLogin}>
          <input
            type="text"
            placeholder="Email"
            className="w-full p-3 border rounded-md focus:outline-none text-black"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
          <input
            type={showPassword ? 'text' : 'password'}
            placeholder="Password"
            className="w-full p-3 border rounded-md focus:outline-none text-black"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />

          <div className="flex items-center justify-between text-sm text-black">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={showPassword}
                onChange={() => setShowPassword((prev) => !prev)}
              />
              Show Password
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={rememberMe}
                onChange={() => setRememberMe((prev) => !prev)}
              />
              Remember Me
            </label>
          </div>

          <button
            type="submit"
            className="w-full py-3 bg-gradient-to-r from-pink-500 to-blue-500 text-white font-semibold rounded-md hover:scale-105 transition"
          >
            Login
          </button>
        </form>

        <div className="mt-4 text-center">
          <p className="text-sm text-gray-600 mb-2">Don't have an account?</p>
          <a
            href="/signup"
            className="text-blue-600 hover:text-blue-800 font-semibold underline"
          >
            Sign Up
          </a>
        </div>
      </div>
    </div>
  );
};

export default Login;
