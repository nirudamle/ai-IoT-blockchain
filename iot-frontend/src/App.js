import React, { useState, useEffect } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate } from 'react-router-dom';
import Dashboard from './components/Dashboard/Dashboard';
import RealTimeMonitoring from './components/RealTimeMonitoring/RealTimeMonitoring';
import BlockchainView from './components/BlockchainView/BlockchainView';
import Reports from './components/Reports/Reports';
import Navigation from './components/Common/Navigation';
import { SocketProvider } from './hooks/useWebSocket';
import './styles/globals.css';
// ... rest of the code remains the same

function App() {
  const [systemStatus, setSystemStatus] = useState({
    totalSensors: 0,
    activeConnections: 0,
    anomaliesDetected: 0,
    blockchainCommits: 0,
    mongoWrites: 0
  });

  return (
    <SocketProvider>
      <Router>
        <div className="min-h-screen bg-gray-50">
          <Navigation />
          <div className="container mx-auto px-4 py-8">
            <Routes>
              <Route path="/" element={<Dashboard systemStatus={systemStatus} setSystemStatus={setSystemStatus} />} />
              <Route path="/monitoring" element={<RealTimeMonitoring />} />
              <Route path="/blockchain" element={<BlockchainView />} />
              <Route path="/reports" element={<Reports />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </div>
        </div>
      </Router>
    </SocketProvider>
  );
}

export default App;