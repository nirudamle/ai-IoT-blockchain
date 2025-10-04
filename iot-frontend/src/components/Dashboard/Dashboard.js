import React, { useState, useEffect } from 'react';
import { io } from 'socket.io-client';
import StatCard from '../Common/StatCard';
import AnomalyChart from '../Charts/AnomalyChart';
import SensorStatus from './SensorStatus';
import MultiSensorChartView from '../Charts/MultiSensorChartView';

const Dashboard = ({ systemStatus, setSystemStatus }) => {
  const [recentData, setRecentData] = useState([]);
  const [alerts, setAlerts] = useState([]);

  useEffect(() => {
    const socket = io('http://localhost:3001');
    
    socket.on('system_stats', (data) => {
      setSystemStatus(data);
    });

    socket.on('incomingdata', (data) => {
      setRecentData(prev => [data, ...prev.slice(0, 9)]);
    });

    socket.on('anomaly_alert', (alert) => {
      setAlerts(prev => [alert, ...prev.slice(0, 4)]);
    });

    return () => socket.disconnect();
  }, [setSystemStatus]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="text-center">
        <h1 className="text-4xl font-bold text-gray-800 mb-2">
          IoT Sensor Monitoring Dashboard
        </h1>
        <p className="text-gray-600">
          Real-time monitoring of sensor data with anomaly detection
        </p>
      </div>

      {/* Statistics Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-6 mb-8">
        <StatCard
          title="Total Sensors"
          value={systemStatus.totalSensors}
          icon="📡"
          color="blue"
        />
        <StatCard
          title="Active Connections"
          value={systemStatus.activeConnections}
          icon="🔗"
          color="green"
        />
        <StatCard
          title="Anomalies Detected"
          value={systemStatus.anomaliesDetected}
          icon="🚨"
          color="red"
        />
        <StatCard
          title="Blockchain Commits"
          value={systemStatus.blockchainCommits}
          icon="⛓️"
          color="purple"
        />
        <StatCard
          title="MongoDB Writes"
          value={systemStatus.mongoWrites}
          icon="🗄️"
          color="orange"
        />
      </div>

      {/* Alerts and Anomaly Charts Section */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Recent Alerts */}
        <div className="lg:col-span-1">
          <div className="bg-white rounded-lg shadow-lg p-6">
            <h2 className="text-xl font-bold mb-4 text-gray-800">Recent Alerts</h2>
            <div className="space-y-3">
              {alerts.length > 0 ? (
                alerts.map((alert, index) => (
                  <div
                    key={index}
                    className="p-3 bg-red-50 border border-red-200 rounded-lg"
                  >
                    <div className="flex justify-between items-center">
                      <span className="font-semibold text-red-700">
                        Anomaly Detected
                      </span>
                      <span className="text-sm text-red-600">
                        {new Date(alert.timestamp).toLocaleTimeString()}
                      </span>
                    </div>
                    <p className="text-sm text-red-600 mt-1">
                      Sensor {alert.sensor_id}: {alert.type}
                    </p>
                  </div>
                ))
              ) : (
                <p className="text-gray-500 text-center py-4">
                  No recent alerts
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Anomaly Chart */}
        <div className="lg:col-span-2">
          <div className="bg-white rounded-lg shadow-lg p-6">
            <h2 className="text-xl font-bold mb-4 text-gray-800">Anomaly Trends</h2>
            <AnomalyChart data={recentData} />
          </div>
        </div>
      </div>

      {/* Multi-Sensor Chart View */}
      <div className="bg-white rounded-lg shadow-lg p-6">
        <h2 className="text-xl font-bold mb-4 text-gray-800">Multi-Sensor Overview</h2>
        <MultiSensorChartView />
      </div>

      {/* Sensor Status */}
      <SensorStatus />
    </div>
  );
};

export default Dashboard;
