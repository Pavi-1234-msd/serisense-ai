import React, { useState, useEffect } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useLanguage } from '../context/LanguageContext';
import { useAuth } from '../context/AuthContext';
import { checkApiHealth } from '../services/api';
import './Navbar.css';

function Navbar() {
  const location = useLocation();
  const navigate = useNavigate();
  const { lang, changeLanguage, t, languages } = useLanguage();
  const { user, logout } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [status, setStatus] = useState('checking');
  const isApiLive = status === 'live';

  useEffect(() => {
    let stopped = false;
    let checking = false;
    let timer;
    let failures = 0;

    const verifyBackend = async () => {
      if (stopped || checking) return;
      clearTimeout(timer);
      if (!navigator.onLine) {
        setStatus('offline');
        return;
      }
      checking = true;
      let delay = 60000;
      try {
        const res = await checkApiHealth();
        if (!stopped) setStatus(res?.status === 'healthy' ? 'live' : 'degraded');
        failures = 0;
      } catch (err) {
        const code = err.response?.status;
        if (!stopped) setStatus(code === 429 ? 'busy' : code === 503 ? 'degraded' : 'unavailable');
        const retry = Number(err.response?.headers?.['retry-after']);
        delay = Math.max(Math.min(300000, 30000 * 2 ** Math.min(++failures, 4)),
          Number.isFinite(retry) ? Math.min(retry * 1000, 3600000) : 0);
      } finally {
        checking = false;
        if (!stopped) {
          if (!navigator.onLine) setStatus('offline');
          timer = setTimeout(verifyBackend, delay);
        }
      }
    };

    const offline = () => setStatus('offline');
    verifyBackend();
    window.addEventListener('online', verifyBackend);
    window.addEventListener('offline', offline);
    return () => {
      stopped = true;
      clearTimeout(timer);
      window.removeEventListener('online', verifyBackend);
      window.removeEventListener('offline', offline);
    };
  }, []);

  const links = [
    { path: '/dashboard', icon: '📊', label: t('nav_dashboard', 'Dashboard') },
    { path: '/leaf-disease', icon: '🌿', label: t('nav_leaf', 'Leaf Disease') },
    { path: '/climate', icon: '🌡️', label: t('nav_climate', 'Climate Advisory') },
    { path: '/silkworm', icon: '🐛', label: t('nav_silkworm', 'Silkworm Disease') },
    { path: '/history', icon: '📜', label: t('nav_history', 'History') },
    { path: '/profile', icon: '👤', label: t('nav_profile', 'Profile') },
  ];

  if (user && user.role === 'ADMIN') {
    links.push({ path: '/admin', icon: '🛡️', label: t('nav_admin', 'Admin') });
  }

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <nav className="navbar">
      <div className="navbar-container">
        {/* Brand Section */}
        <div className="navbar-left">
          <Link to="/" className="navbar-brand" onClick={() => setMobileMenuOpen(false)}>
            <span className="brand-logo">🐛</span>
            <span className="brand-name">{t('app_title', 'SeriSense AI')}</span>
          </Link>
        </div>

        {/* Center / Collapsible Links & Controls */}
        <div className={`navbar-collapse ${mobileMenuOpen ? 'active' : ''}`}>
          {/* Main Navigation Links */}
          <div className="navbar-nav-links">
            <Link to="/" className={`nav-link ${location.pathname === '/' ? 'active' : ''}`} onClick={() => setMobileMenuOpen(false)}>
              <span className="nav-item-icon">🏠</span>
              <span className="nav-item-text">{t('nav_home', 'Home')}</span>
            </Link>

            {user && (
              links.map(link => (
                <Link
                  key={link.path}
                  to={link.path}
                  className={`nav-link ${location.pathname === link.path ? 'active' : ''}`}
                  onClick={() => setMobileMenuOpen(false)}
                >
                  <span className="nav-item-icon">{link.icon}</span>
                  <span className="nav-item-text">{link.label}</span>
                </Link>
              ))
            )}
          </div>

          {/* Right Action Utilities */}
          <div className="navbar-actions">
            {/* User Badge / Auth Button */}
            {user ? (
              <div className="user-profile-badge">
                <span className="farmer-badge-info" title={user.email}>
                  👨‍🌾 {user.full_name || user.email.split('@')[0]}
                </span>
                <button onClick={handleLogout} className="btn-logout-nav" title="Log out">
                  {t('logout', 'Logout')}
                </button>
              </div>
            ) : (
              <button onClick={() => { setMobileMenuOpen(false); navigate('/login'); }} className="btn-farmer-login">
                🔑 {t('login_register', 'Login / Register')}
              </button>
            )}

            {/* Language Selector */}
            <div className="lang-selector-wrapper">
              <span className="lang-icon">🌐</span>
              <select
                className="lang-select"
                value={lang}
                onChange={(e) => changeLanguage(e.target.value)}
                title="Select Regional Language"
              >
                {languages.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Dynamic Live / Offline Status Pill */}
            <div
              className={`demo-mode-pill ${isApiLive ? 'api-live' : 'api-offline'}`}
              title={t('service_' + status)}
            >
              <span className="demo-dot">{isApiLive ? '🟢' : '🟡'}</span>
              <span className="demo-text">{t('service_' + status)}</span>
            </div>
          </div>
        </div>

        {/* Mobile Toggle Hamburger */}
        <button 
          className="mobile-menu-toggle"
          onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
          aria-label="Toggle navigation"
        >
          {mobileMenuOpen ? '✖' : '☰'}
        </button>
      </div>
    </nav>
  );
}

export default Navbar;