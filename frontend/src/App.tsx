import { Link, Route, Routes } from 'react-router-dom';

import { EmptyState } from './components/States';
import { ScanDetailPage } from './pages/ScanDetailPage';
import { ScansPage } from './pages/ScansPage';

export function App() {
  return (
    <div className="app">
      <nav className="topbar">
        <Link to="/" className="brand">
          Mini Gauntlet
        </Link>
        <span className="muted small">Cloud posture scanner</span>
      </nav>
      <main>
        <Routes>
          <Route path="/" element={<ScansPage />} />
          <Route path="/scans/:scanId" element={<ScanDetailPage />} />
          <Route
            path="*"
            element={
              <div className="page">
                <EmptyState title="Page not found">
                  <Link to="/">Go to scans</Link>
                </EmptyState>
              </div>
            }
          />
        </Routes>
      </main>
    </div>
  );
}
