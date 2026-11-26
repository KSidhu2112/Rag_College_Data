import React, { useState, useRef, useEffect, useCallback } from 'react';
import axios from 'axios';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  LayoutDashboard, MessageSquare, Search, Upload, TrendingUp,
  GraduationCap, Send, Bot, User, Loader2, Copy, Check, ChevronLeft,
  Building2, Calendar, Award, Users, DollarSign, FileText,
  BarChart3, RefreshCw, AlertTriangle, CheckCircle, XCircle,
  Info, Menu, X, Sparkles, Database, Briefcase
} from 'lucide-react';
import { motion as Motion, AnimatePresence } from 'framer-motion';
import './App.css';

// Use Vite's proxy during local development. Deployments can set
// VITE_API_BASE_URL (for example, https://api.example.edu) at build time.
const API = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');

// =============================================
// Helpers
// =============================================
const fmt_lpa = (val) => val ? `₹${(val / 100000).toFixed(1)}L` : '—';
const fmt_num = (val) => (val !== null && val !== undefined) ? val.toLocaleString() : '—';

const YEARS = [2021, 2022, 2023, 2024, 2025, 2026];

const PLACEMENT_SUGGESTIONS = [
  'How many students were placed in Google from 2021 to 2026?',
  'Which company recruited the most students in 2025?',
  'What was the highest package in 2024?',
  'Compare TCS placements from 2021 to 2026.',
  'Which companies offered packages above 10 LPA in 2025?',
  'Which companies visited our college every year?',
  'Show Amazon placements across all available years.',
  'What is the total number of placements in each year?',
  'Which companies offered internships and what were their stipends?',
  'Compare the highest packages across all six years.',
];

// =============================================
// App
// =============================================
export default function App() {
  const [page, setPage] = useState('dashboard');
  const [sidebarOpen, setSidebarOpen] = useState(window.innerWidth > 768);
  const [dbStatus, setDbStatus] = useState(null);
  const [stats, setStats] = useState(null);
  const [statsLoading, setStatsLoading] = useState(false);
  const [selectedCompany, setSelectedCompany] = useState(null);

  // Fetch DB status & stats on mount
  useEffect(() => {
    fetchDbStatus();
  }, []);

  useEffect(() => {
    if (page === 'dashboard') fetchStats();
  }, [page]);

  const fetchDbStatus = async () => {
    try {
      const res = await axios.get(`${API}/placement/db-status`);
      setDbStatus(res.data);
    } catch {
      setDbStatus({ connected: false });
    }
  };

  const fetchStats = async () => {
    setStatsLoading(true);
    try {
      const res = await axios.get(`${API}/placement/stats`);
      setStats(res.data);
    } catch {
      setStats(null);
    } finally {
      setStatsLoading(false);
    }
  };

  const openCompany = (name) => {
    setSelectedCompany(name);
    setPage('company-detail');
  };

  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'chatbot', label: 'AI Chatbot', icon: MessageSquare },
    { id: 'search', label: 'Company Search', icon: Search },
    { id: 'upload', label: 'Process PDFs', icon: Upload },
  ];

  const renderPage = () => {
    switch (page) {
      case 'dashboard': return <DashboardPage stats={stats} loading={statsLoading} dbStatus={dbStatus} />;
      case 'search': return <SearchPage onCompanyClick={openCompany} />;
      case 'company-detail': return <CompanyDetailPage company={selectedCompany} onBack={() => setPage('search')} />;
      case 'chatbot': return <ChatbotPage />;
      case 'upload': return <UploadPage />;
      default: return <DashboardPage stats={stats} loading={statsLoading} dbStatus={dbStatus} />;
    }
  };

  return (
    <div className="app">
      {/* Sidebar overlay mobile */}
      <AnimatePresence>
        {sidebarOpen && window.innerWidth <= 768 && (
          <Motion.div
            key="overlay"
            initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
            style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)', zIndex: 150 }}
            onClick={() => setSidebarOpen(false)}
          />
        )}
      </AnimatePresence>

      {/* Sidebar */}
      <aside className={`sidebar ${sidebarOpen ? '' : 'collapsed'}`}>
        <div className="sidebar-header">
          <div className="logo-row">
            <div className="logo-icon">
              <GraduationCap size={18} color="white" />
            </div>
            <span className="logo-name">CVR PlaceIQ</span>
          </div>
          <div className="logo-sub">Placement Intelligence</div>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Navigation</div>
          {navItems.map((item) => (
            <button
              key={item.id}
              className={`nav-item ${page === item.id || (item.id === 'search' && page === 'company-detail') ? 'active' : ''}`}
              onClick={() => { setPage(item.id); if (window.innerWidth <= 768) setSidebarOpen(false); }}
            >
              <span className="nav-icon">{React.createElement(item.icon, { size: 16 })}</span>
              {item.label}
            </button>
          ))}

          {dbStatus && (
            <>
              <div className="nav-section-label" style={{ marginTop: 12 }}>Data Status</div>
              <div style={{ padding: '8px 12px', display: 'flex', flexDirection: 'column', gap: 6, fontSize: '0.78rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: dbStatus.connected ? '#10b981' : '#f43f5e' }}>
                  {dbStatus.connected ? <CheckCircle size={13} /> : <XCircle size={13} />}
                  MongoDB {dbStatus.connected ? 'Connected' : 'Disconnected'}
                </div>
                {dbStatus.collections && (
                  <>
                    <div style={{ color: 'var(--text-muted)', display: 'flex', gap: 6 }}>
                      <Database size={12} />
                      {dbStatus.collections.placement_records} records
                    </div>
                    <div style={{ color: 'var(--text-muted)', display: 'flex', gap: 6 }}>
                      <FileText size={12} />
                      {dbStatus.collections.placement_documents} chunks
                    </div>
                  </>
                )}
                {dbStatus.available_years?.length > 0 && (
                  <div style={{ color: 'var(--text-muted)', fontSize: '0.72rem' }}>
                    Years: {dbStatus.available_years.join(', ')}
                  </div>
                )}
              </div>
            </>
          )}
        </nav>

        <div className="sidebar-footer">
          <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textAlign: 'center', padding: '4px 0' }}>
            CVR College of Engineering
          </div>
        </div>
      </aside>

      {/* Main */}
      <div className="main-content">
        <header className="main-header">
          <div className="header-left">
            <button className="menu-btn" onClick={() => setSidebarOpen(v => !v)} id="sidebar-toggle">
              {sidebarOpen ? <X size={16} /> : <Menu size={16} />}
            </button>
            <span className="header-title">
              {page === 'dashboard' && 'Placement Dashboard'}
              {page === 'chatbot' && 'AI Placement Chatbot'}
              {page === 'search' && 'Company Search'}
              {page === 'company-detail' && selectedCompany}
              {page === 'upload' && 'Process PDFs'}
            </span>
          </div>
          <div className="header-right">
            <div className="status-pill">
              <div className="status-dot" />
              System Online
            </div>
          </div>
        </header>

        <div className="page-container custom-scrollbar">
          <AnimatePresence mode="wait">
            <Motion.div
              key={page + selectedCompany}
              initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
              style={{ height: page === 'chatbot' ? '100%' : 'auto', minHeight: page === 'chatbot' ? '100%' : 'auto' }}
            >
              {renderPage()}
            </Motion.div>
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}

// =============================================
// Dashboard Page
// =============================================
function DashboardPage({ stats, loading, dbStatus }) {
  const totalStudents = stats?.perYear?.reduce((s, y) => s + (y.total || 0), 0) || 0;

  return (
    <div className="dashboard-page">
      <div className="page-hero">
        <h1>
          <span className="gradient-text">CVR Placement</span><br />Intelligence Hub
        </h1>
        <p>AI-powered analytics across 6 years of placement data</p>
      </div>

      {/* Quick stats */}
      <div className="stats-grid">
        <StatCard icon={<Users size={20} />} variant="primary"
          value={loading ? '...' : fmt_num(totalStudents)}
          label="Total Placements (2021–2026)" />
        <StatCard icon={<Building2 size={20} />} variant="gold"
          value={loading ? '...' : fmt_num(stats?.totalCompanies)}
          label="Unique Companies" />
        <StatCard icon={<Award size={20} />} variant="teal"
          value={loading ? '...' : fmt_lpa(stats?.overallMaxSalary)}
          label={`Highest Package${stats?.overallMaxSalaryCompany ? ` (${stats.overallMaxSalaryCompany})` : ''}`} />
        <StatCard icon={<Calendar size={20} />} variant="rose"
          value={loading ? '...' : (stats?.availableYears?.length ?? 0).toString()}
          label="Academic Years Covered" />
      </div>

      {/* DB not connected notice */}
      {dbStatus && !dbStatus.connected && (
        <div className="notice-card warning">
          <div className="notice-title"><AlertTriangle size={16} style={{ color: '#f59e0b' }} /> Database Not Connected</div>
          <div className="notice-body">
            Could not connect to MongoDB Atlas. Please check your <code>MONGO_URI</code> in <code>backend/.env</code> and ensure your IP is whitelisted.
          </div>
        </div>
      )}

      {/* Empty state */}
      {dbStatus?.connected && stats?.totalRecords === 0 && (
        <div className="notice-card">
          <div className="notice-title"><Info size={16} style={{ color: '#818cf8' }} /> No placement data yet</div>
          <div className="notice-body">
            Go to <strong>Process PDFs</strong> to process all placement PDFs (2021–2026) and populate the database.
          </div>
        </div>
      )}

      {/* Year breakdown */}
      {stats?.perYear?.length > 0 && (
        <div>
          <div className="section-title"><BarChart3 size={18} color="#818cf8" /> Year-wise Overview</div>
          <div className="year-grid">
            {stats.perYear.map(y => (
              <div key={y._id} className="year-card">
                <div className="year-label">{y._id}</div>
                <div className="year-stat">{y.companiesCount} companies</div>
                <div className="year-total" style={{ color: '#a5b4fc' }}>{fmt_num(y.total)} placed</div>
                {y.maxSalary && (
                  <div className="year-stat" style={{ marginTop: 4, color: '#f59e0b' }}>
                    Max: {fmt_lpa(y.maxSalary)}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Vector search index guide */}
      <div className="notice-card">
        <div className="notice-title" style={{ color: '#818cf8' }}>
          <Info size={16} /> MongoDB Atlas Vector Search Index Setup
        </div>
        <div className="notice-body">
          After processing PDFs, create the <strong>placement_vector_index</strong> in MongoDB Atlas (Search Indexes → Create → JSON):
          <div className="notice-code">{`{
  "fields": [
    { "type": "vector", "path": "embedding", "numDimensions": 384, "similarity": "cosine" },
    { "type": "filter", "path": "year" },
    { "type": "filter", "path": "company" }
  ]
}`}</div>
        </div>
      </div>
    </div>
  );
}

function StatCard({ icon, variant, value, label }) {
  return (
    <div className={`stat-card ${variant}`}>
      <div className={`stat-icon ${variant}`}>{icon}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

// =============================================
// Company Search Page
// =============================================
function SearchPage({ onCompanyClick }) {
  const [query, setQuery] = useState('');
  const [yearFilter, setYearFilter] = useState(null);
  const [companies, setCompanies] = useState([]);
  const [loading, setLoading] = useState(false);
  const searchTimer = useRef(null);

  const doSearch = useCallback(async (q, year) => {
    setLoading(true);
    try {
      const params = { limit: 60 };
      if (q) params.q = q;
      if (year) params.year = year;
      const res = await axios.get(`${API}/placement/companies`, { params });
      setCompanies(res.data.companies || []);
    } catch {
      setCompanies([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    clearTimeout(searchTimer.current);
    searchTimer.current = setTimeout(() => doSearch(query, yearFilter), 350);
  }, [query, yearFilter, doSearch]);

  return (
    <div className="search-page">
      <div className="section-title"><Search size={18} color="#818cf8" /> Company Search</div>

      <div className="search-bar-container">
        <div className="search-input-wrap">
          <Search size={16} />
          <input
            id="company-search-input"
            className="search-input"
            placeholder="Search companies (e.g. Google, TCS, Amazon)..."
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div className="year-filter-row">
        <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)', alignSelf: 'center', fontWeight: 600 }}>Filter by year:</span>
        <button className={`year-pill ${!yearFilter ? 'active' : ''}`} onClick={() => setYearFilter(null)}>All</button>
        {YEARS.map(y => (
          <button key={y} className={`year-pill ${yearFilter === y ? 'active' : ''}`} onClick={() => setYearFilter(yearFilter === y ? null : y)}>
            {y}
          </button>
        ))}
      </div>

      {loading && (
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', color: 'var(--text-muted)', fontSize: '0.85rem', padding: '8px 0' }}>
          <Loader2 size={16} style={{ animation: 'spin-slow 1s linear infinite' }} /> Searching...
        </div>
      )}

      {!loading && companies.length === 0 && (
        <div style={{ padding: '40px 0', textAlign: 'center', color: 'var(--text-muted)' }}>
          {query ? 'No companies found. Try processing PDFs first.' : 'Start typing to search companies.'}
        </div>
      )}

      <div className="company-grid">
        {companies.map((c, i) => (
          <Motion.div
            key={c._id}
            initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.03 }}
          >
            <CompanyCard data={c} onClick={() => onCompanyClick(c._id)} />
          </Motion.div>
        ))}
      </div>
    </div>
  );
}

function CompanyCard({ data, onClick }) {
  const sortedYears = [...(data.years || [])].sort();
  return (
    <div className="company-card" onClick={onClick} id={`company-card-${data._id?.replace(/\s/g, '-')}`}>
      <div className="company-card-name">
        <div className="company-dot" />
        {data._id}
      </div>
      <div className="company-card-meta">
        {data.totalStudents > 0 && (
          <div className="company-card-stat"><Users size={12} /> {fmt_num(data.totalStudents)} students</div>
        )}
        {data.maxSalary && (
          <div className="company-card-stat"><DollarSign size={12} /> Max: {fmt_lpa(data.maxSalary)}</div>
        )}
      </div>
      <div className="year-tags">
        {sortedYears.map(y => <span key={y} className="year-tag">{y}</span>)}
      </div>
    </div>
  );
}

// =============================================
// Company Detail Page
// =============================================
function CompanyDetailPage({ company, onBack }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!company) return;
    axios.get(`${API}/placement/company/${encodeURIComponent(company)}`)
      .then(res => setData(res.data))
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [company]);

  const yearly = data?.yearlyAggregated || [];
  const totalStudents = yearly.reduce((s, r) => s + (r.studentsPlaced || 0), 0);
  const maxSalary = Math.max(...yearly.map(r => r.maxSalary || 0).filter(Boolean), 0) || null;

  return (
    <div className="company-detail-page">
      <button className="back-btn" onClick={onBack} id="back-to-search">
        <ChevronLeft size={16} /> Back to Search
      </button>

      {loading && <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)' }}><Loader2 size={24} style={{ animation: 'spin-slow 1s linear infinite' }} /></div>}

      {!loading && !data && (
        <div className="notice-card warning">
          <div className="notice-title"><AlertTriangle size={16} /> No data found</div>
          <div className="notice-body">No placement records found for <strong>{company}</strong>. Process the PDFs first.</div>
        </div>
      )}

      {!loading && data && (
        <>
          <div className="company-hero">
            <div className="company-hero-name gradient-text">{company}</div>
            <div className="company-hero-stats">
              <div className="hero-stat">
                <div className="hero-stat-value" style={{ color: '#a5b4fc' }}>{fmt_num(totalStudents)}</div>
                <div className="hero-stat-label">Total Placed</div>
              </div>
              {maxSalary && (
                <div className="hero-stat">
                  <div className="hero-stat-value" style={{ color: '#f59e0b' }}>{fmt_lpa(maxSalary)}</div>
                  <div className="hero-stat-label">Max Package</div>
                </div>
              )}
              <div className="hero-stat">
                <div className="hero-stat-value" style={{ color: '#2dd4bf' }}>{yearly.length}</div>
                <div className="hero-stat-label">Years Present</div>
              </div>
            </div>
          </div>

          {/* Year-by-year table */}
          {yearly.length > 0 && (
            <div>
              <div className="section-title"><Calendar size={16} color="#818cf8" /> Year-wise Placement Data</div>
              <div className="table-wrap">
                <table className="placement-table">
                  <thead>
                    <tr>
                      <th>Year</th>
                      <th>Academic Year</th>
                      <th>Students Placed</th>
                      <th>Max Package</th>
                      <th>Avg Package</th>
                      <th>Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {yearly.map(row => (
                      <tr key={row._id}>
                        <td style={{ color: '#a5b4fc', fontWeight: 700 }}>{row._id}</td>
                        <td>{row._id - 1}-{String(row._id).slice(2)}</td>
                        <td style={{ fontWeight: 600 }}>{row.studentsPlaced ?? '—'}</td>
                        <td style={{ color: '#f59e0b' }}>{fmt_lpa(row.maxSalary)}</td>
                        <td>{fmt_lpa(row.avgSalary)}</td>
                        <td style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                          {(row.sources || []).map(s => s.split('/').pop()).join(', ')}
                        </td>
                      </tr>
                    ))}
                    {yearly.length > 1 && (
                      <tr style={{ borderTop: '2px solid rgba(99,102,241,0.3)' }}>
                        <td style={{ fontWeight: 800, color: 'var(--text)' }}>Total</td>
                        <td>—</td>
                        <td style={{ fontWeight: 800, color: '#a5b4fc' }}>{totalStudents}</td>
                        <td style={{ color: '#f59e0b', fontWeight: 700 }}>{fmt_lpa(maxSalary)}</td>
                        <td>—</td>
                        <td>—</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Granular records */}
          {data.records?.length > 0 && (
            <div>
              <div className="section-title"><FileText size={16} color="#818cf8" /> All Records</div>
              <div className="table-wrap">
                <table className="placement-table">
                  <thead>
                    <tr>
                      <th>Year</th>
                      <th>Students</th>
                      <th>Package</th>
                      <th>Role</th>
                      <th>Type</th>
                      <th>Source</th>
                      <th>Page</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.records.map((r, i) => (
                      <tr key={i}>
                        <td style={{ color: '#a5b4fc', fontWeight: 600 }}>{r.year}</td>
                        <td>{r.studentsPlaced ?? '—'}</td>
                        <td style={{ color: '#f59e0b' }}>{r.isInternship ? fmt_lpa(r.internshipStipend) + '/mo' : fmt_lpa(r.salary)}</td>
                        <td style={{ fontSize: '0.8rem' }}>{r.role || '—'}</td>
                        <td>
                          <span className={`badge ${r.isInternship ? 'badge-gold' : 'badge-green'}`}>
                            {r.isInternship ? 'Intern' : 'FTE'}
                          </span>
                        </td>
                        <td style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{r.source}</td>
                        <td>{r.page || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

// =============================================
// Chatbot Page
// =============================================
function createSessionRecord() {
  return {
    id: `sess_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    title: 'New Chat',
    messages: [],
    createdAt: new Date().toISOString(),
  };
}

function ChatbotPage() {
  const [sessions, setSessions] = useState(() => {
    try {
      const saved = localStorage.getItem('cvr_placement_sessions');
      const parsed = saved ? JSON.parse(saved) : [];
      return Array.isArray(parsed) && parsed.length > 0 ? parsed : [createSessionRecord()];
    } catch {
      return [createSessionRecord()];
    }
  });
  const [currentSession, setCurrentSession] = useState(() => sessions[0]?.id ?? null);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [mode, setMode] = useState('placement'); // 'placement' | 'general'
  const chatEndRef = useRef(null);
  const textareaRef = useRef(null);

  useEffect(() => {
    if (sessions.length > 0) localStorage.setItem('cvr_placement_sessions', JSON.stringify(sessions));
  }, [sessions]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [sessions, loading]);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${textareaRef.current.scrollHeight}px`;
    }
  }, [input]);

  const createSession = () => {
    const s = createSessionRecord();
    setSessions(prev => [s, ...prev]);
    setCurrentSession(s.id);
  };

  const activeSession = sessions.find(s => s.id === currentSession) || { messages: [] };

  const send = async (e) => {
    e?.preventDefault();
    const q = input.trim();
    if (!q || loading) return;
    setInput('');
    setLoading(true);

    // Add user message
    setSessions(prev => prev.map(s => s.id !== currentSession ? s : {
      ...s,
      title: s.messages.length === 0 ? q.slice(0, 36) + (q.length > 36 ? '…' : '') : s.title,
      messages: [...s.messages, { role: 'user', content: q, ts: Date.now() }],
    }));

    try {
      const endpoint = mode === 'placement' ? '/placement/chat' : '/chat';
      const body = mode === 'placement'
        ? { question: q, session_id: currentSession }
        : { question: q, session_id: currentSession };

      const res = await axios.post(`${API}${endpoint}`, body);
      const answer = res.data.answer;
      const sources = res.data.sources || (res.data.source ? [res.data.source] : []);

      setSessions(prev => prev.map(s => s.id !== currentSession ? s : {
        ...s,
        messages: [...s.messages, { role: 'assistant', content: answer, sources, ts: Date.now() }],
      }));
    } catch (err) {
      const errMsg = err.response?.data?.detail || 'Sorry, I encountered an error. Please ensure the backend is running.';
      setSessions(prev => prev.map(s => s.id !== currentSession ? s : {
        ...s,
        messages: [...s.messages, { role: 'assistant', content: errMsg, ts: Date.now() }],
      }));
    } finally {
      setLoading(false);
    }
  };

  const fillSuggestion = (text) => setInput(text);

  return (
    <div className="chat-page" style={{ height: 'calc(100vh - var(--header-height))' }}>
      {/* Mode bar */}
      <div className="chat-header-bar">
        <Sparkles size={14} style={{ color: '#a5b4fc' }} />
        <button
          className={`chat-mode-pill placement ${mode === 'placement' ? '' : 'general'}`}
          onClick={() => setMode('placement')}
          id="mode-placement"
        >
          🎓 Placement Intelligence
        </button>
        <button
          className={`chat-mode-pill general ${mode === 'general' ? 'placement' : ''}`}
          onClick={() => setMode('general')}
          id="mode-general"
        >
          💬 General College Chat
        </button>
        <div style={{ flex: 1 }} />
        <button
          className="back-btn"
          style={{ fontSize: '0.75rem', padding: '5px 10px' }}
          onClick={createSession}
          id="new-chat-btn"
        >
          + New Chat
        </button>
      </div>

      {/* Chat area */}
      <div className="chat-area custom-scrollbar">
        <div className="messages-list">
          {activeSession.messages.length === 0 && (
            <div className="chat-welcome">
              <div className="chat-welcome-icon">
                <GraduationCap size={30} color="white" />
              </div>
              <h2>CVR Placement <span className="gradient-text">Intelligence</span></h2>
              <p>
                Ask anything about CVR College placements from 2021 to 2026. I can show year-wise breakdowns,
                compare companies, find highest packages, and much more.
              </p>
              <div className="suggestion-pills">
                {PLACEMENT_SUGGESTIONS.slice(0, 6).map((s, i) => (
                  <button key={i} className="suggestion-pill" onClick={() => fillSuggestion(s)}>{s}</button>
                ))}
              </div>
            </div>
          )}

          {activeSession.messages.map((msg, i) => (
            <ChatBubble key={i} msg={msg} />
          ))}

          {loading && (
            <div className="typing-row">
              <div className="msg-avatar bot"><Bot size={16} /></div>
              <div className="typing-bubble">
                <div className="typing-dot" /><div className="typing-dot" /><div className="typing-dot" />
              </div>
            </div>
          )}

          <div ref={chatEndRef} />
        </div>
      </div>

      {/* Input */}
      <div className="chat-input-area">
        <form className="chat-input-form" onSubmit={send}>
          <div className="chat-input-box">
            <textarea
              ref={textareaRef}
              className="chat-textarea"
              id="chat-input-field"
              placeholder={mode === 'placement' ? 'Ask about CVR placements...' : 'Ask about college...'}
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }}
              rows={1}
            />
            <button type="submit" className="send-button" disabled={!input.trim() || loading} id="send-btn">
              {loading ? <div className="loading-ring" style={{ width: 16, height: 16 }} /> : <Send size={16} />}
            </button>
          </div>
          <div className="chat-input-footer">
            CVR Placement AI • Answers based on actual placement records. Never invents data.
          </div>
        </form>
      </div>
    </div>
  );
}

function ChatBubble({ msg }) {
  const [copied, setCopied] = useState(false);
  const isUser = msg.role === 'user';

  const copy = () => {
    navigator.clipboard.writeText(msg.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={`message-row ${isUser ? 'user' : 'assistant'}`}>
      <div className={`msg-avatar ${isUser ? 'user' : 'bot'}`}>
        {isUser ? <User size={16} /> : <Bot size={16} />}
      </div>
      <div className="msg-body">
        <div className={`msg-bubble ${isUser ? 'user' : 'bot'}`}>
          <div className="markdown-body">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
          </div>
        </div>
        <div className="msg-meta">
          {!isUser && msg.sources?.length > 0 && (
            <div className="msg-source">
              <Database size={10} />
              {msg.sources.slice(0, 2).join(' • ')}
            </div>
          )}
          <button className="copy-btn" onClick={copy} title="Copy">
            {copied ? <Check size={13} color="#10b981" /> : <Copy size={13} />}
          </button>
          <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
            {new Date(msg.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
          </span>
        </div>
      </div>
    </div>
  );
}

// =============================================
// Upload / Process PDFs Page
// =============================================
function UploadPage() {
  const [pdfFiles, setPdfFiles] = useState([]);
  const [filesLoading, setFilesLoading] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [jobs, setJobs] = useState([]);
  const [jobStatuses, setJobStatuses] = useState({});
  const pollTimers = useRef({});

  useEffect(() => {
    fetchFiles();
  }, []);

  const fetchFiles = async () => {
    setFilesLoading(true);
    try {
      const res = await axios.get(`${API}/placement/pdf-files`);
      setPdfFiles(res.data.files || []);
    } catch {
      setPdfFiles([]);
    } finally {
      setFilesLoading(false);
    }
  };

  const processAll = async () => {
    setProcessing(true);
    try {
      const res = await axios.post(`${API}/placement/process`);
      const jobId = res.data.job_id;
      setJobs(prev => [{ id: jobId, label: 'All Placement PDFs' }, ...prev]);
      setJobStatuses(prev => ({ ...prev, [jobId]: { status: 'running' } }));
      pollJob(jobId);
    } catch (e) {
      alert('Failed to start processing: ' + (e.response?.data?.detail || e.message));
    } finally {
      setProcessing(false);
    }
  };

  const pollJob = (jobId) => {
    clearTimeout(pollTimers.current[jobId]);
    pollTimers.current[jobId] = setTimeout(async () => {
      try {
        const res = await axios.get(`${API}/placement/process/status/${jobId}`);
        setJobStatuses(prev => ({ ...prev, [jobId]: res.data }));
        if (res.data.status === 'running') pollJob(jobId);
      } catch {
        setJobStatuses(prev => ({ ...prev, [jobId]: { status: 'failed', error: 'Could not fetch status' } }));
      }
    }, 2000);
  };

  return (
    <div className="upload-page">
      <div className="section-title"><Upload size={18} color="#818cf8" /> Process Placement PDFs</div>

      {/* Info */}
      <div className="notice-card">
        <div className="notice-title" style={{ color: '#818cf8' }}>
          <Info size={16} /> How this works
        </div>
        <div className="notice-body">
          The processor reads all placement PDFs from <code>College_Data/</code>, extracts company names,
          student counts, salary packages, internship stipends using table extraction, generates 384-dim
          embeddings with <code>sentence-transformers/all-MiniLM-L6-v2</code>, and stores everything
          in MongoDB Atlas.
        </div>
      </div>

      {/* PDF file list */}
      <div>
        <div className="section-title" style={{ fontSize: '0.9rem', marginBottom: 10 }}>
          <FileText size={16} color="#818cf8" />
          Available PDF Files
          <button className="back-btn" style={{ marginLeft: 'auto', fontSize: '0.75rem' }} onClick={fetchFiles}>
            <RefreshCw size={13} /> Refresh
          </button>
        </div>

        {filesLoading && <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>Loading files...</div>}

        <div className="pdf-files-list">
          {pdfFiles.map(f => (
            <div key={f.filename} className="pdf-file-row">
              <div className="pdf-file-icon"><FileText size={16} /></div>
              <div className="pdf-file-name">{f.filename}</div>
              <div className="pdf-file-size">{f.size_kb} KB</div>
              <span className={`badge ${f.is_placement ? 'badge-green' : 'badge-indigo'}`}>
                {f.is_placement ? 'Placement' : 'Other'}
              </span>
            </div>
          ))}
          {!filesLoading && pdfFiles.length === 0 && (
            <div style={{ color: 'var(--text-muted)', fontSize: '0.85rem', padding: '12px 0' }}>
              No PDF files found. Make sure <code>College_Data/</code> folder contains placement PDFs.
            </div>
          )}
        </div>
      </div>

      {/* Process button */}
      <button
        className="process-btn"
        onClick={processAll}
        disabled={processing || pdfFiles.filter(f => f.is_placement).length === 0}
        id="process-all-btn"
      >
        {processing ? <><div className="loading-ring" /> Processing...</> : <><Sparkles size={16} /> Process All Placement PDFs</>}
      </button>

      {/* Job statuses */}
      {jobs.length > 0 && (
        <div>
          <div className="section-title" style={{ fontSize: '0.9rem' }}>Processing Jobs</div>
          <div className="status-cards">
            {jobs.map(job => {
              const status = jobStatuses[job.id] || {};
              return (
                <div key={job.id} className="status-card">
                  {status.status === 'running' && <RefreshCw size={16} className="status-icon-running" />}
                  {status.status === 'completed' && <CheckCircle size={16} className="status-icon-ok" />}
                  {status.status === 'failed' && <XCircle size={16} className="status-icon-fail" />}
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{job.label}</div>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 2 }}>
                      {status.status === 'running' && 'Processing...'}
                      {status.status === 'completed' && status.results && (
                        status.results.map(r => (
                          r.success
                            ? `✅ ${r.filename}: ${r.recordsInserted} records, ${r.chunksInserted} chunks`
                            : `❌ ${r.filename || 'unknown'}: ${r.error}`
                        )).join(' | ')
                      )}
                      {status.status === 'completed' && !status.results && 'Completed'}
                      {status.status === 'failed' && (status.error || 'Failed')}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Vector index guide */}
      <div className="notice-card warning">
        <div className="notice-title" style={{ color: '#f59e0b' }}>
          <AlertTriangle size={16} /> Required: Create Vector Search Index
        </div>
        <div className="notice-body">
          After processing, create the search index in MongoDB Atlas under <strong>Search Indexes</strong> for collection <strong>placement_documents</strong> with this JSON config:
          <div className="notice-code">{`{
  "fields": [
    {
      "type": "vector",
      "path": "embedding",
      "numDimensions": 384,
      "similarity": "cosine"
    },
    { "type": "filter", "path": "year" },
    { "type": "filter", "path": "company" }
  ]
}`}</div>
          Index name: <code>placement_vector_index</code>
        </div>
      </div>
    </div>
  );
}
