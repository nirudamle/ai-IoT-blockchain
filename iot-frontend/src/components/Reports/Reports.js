import React, { useState, useEffect } from 'react';
import { reportService } from '../../services/api';

const Reports = () => {
  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);

  useEffect(() => {
    loadReports();
  }, []);

  const loadReports = async () => {
    try {
      const data = await reportService.getReports();
      setReports(data);
    } catch (error) {
      console.error('Error loading reports:', error);
    } finally {
      setLoading(false);
    }
  };

  const generateReport = async (type) => {
    setGenerating(true);
    try {
      const report = await reportService.generateReport(type);
      if (report) {
        setReports(prev => [report, ...prev]);
        alert(`Report generated successfully!`);
      }
    } catch (error) {
      alert('Error generating report');
    } finally {
      setGenerating(false);
    }
  };

  const downloadReport = (report) => {
    // Mock download functionality
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `iot-report-${report.id || Date.now()}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="flex justify-center items-center h-64">
        <div className="loading-spinner"></div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="text-center">
        <h1 className="text-3xl font-bold text-gray-800 mb-2">Reports & Analytics</h1>
        <p className="text-gray-600">Generate and download system reports</p>
      </div>

      {/* Report Generation Buttons */}
      <div className="bg-white rounded-lg shadow-lg p-6">
        <h2 className="text-xl font-bold mb-4 text-gray-800">Generate New Report</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <button
            onClick={() => generateReport('daily')}
            disabled={generating}
            className="p-4 bg-blue-100 border border-blue-300 rounded-lg hover:bg-blue-200 transition-colors disabled:opacity-50"
          >
            <div className="text-2xl mb-2">📊</div>
            <h3 className="font-semibold text-blue-800">Daily Summary</h3>
            <p className="text-sm text-blue-600">24-hour sensor data overview</p>
          </button>
          
          <button
            onClick={() => generateReport('anomaly')}
            disabled={generating}
            className="p-4 bg-red-100 border border-red-300 rounded-lg hover:bg-red-200 transition-colors disabled:opacity-50"
          >
            <div className="text-2xl mb-2">🚨</div>
            <h3 className="font-semibold text-red-800">Anomaly Report</h3>
            <p className="text-sm text-red-600">Detailed anomaly analysis</p>
          </button>
          
          <button
            onClick={() => generateReport('blockchain')}
            disabled={generating}
            className="p-4 bg-purple-100 border border-purple-300 rounded-lg hover:bg-purple-200 transition-colors disabled:opacity-50"
          >
            <div className="text-2xl mb-2">⛓️</div>
            <h3 className="font-semibold text-purple-800">Blockchain Audit</h3>
            <p className="text-sm text-purple-600">Transaction history and verification</p>
          </button>
        </div>
        
        {generating && (
          <div className="mt-4 p-3 bg-yellow-100 border border-yellow-300 rounded-lg text-center">
            <div className="loading-spinner mx-auto mb-2"></div>
            <p className="text-yellow-700">Generating report...</p>
          </div>
        )}
      </div>

      {/* Existing Reports */}
      <div className="bg-white rounded-lg shadow-lg p-6">
        <h2 className="text-xl font-bold mb-4 text-gray-800">Available Reports</h2>
        
        {reports.length === 0 ? (
          <div className="text-center py-8 text-gray-500">
            <div className="text-4xl mb-4">📋</div>
            <p>No reports generated yet</p>
            <p className="text-sm">Use the buttons above to generate your first report</p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Report ID</th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Generated</th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Size</th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Actions</th>
                </tr>
              </thead>
              <tbody className="bg-white divide-y divide-gray-200">
                {reports.map((report, index) => (
                  <tr key={report.id || index} className="hover:bg-gray-50">
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                      {report.id || `REPORT-${index + 1}`}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      <span className={`px-2 py-1 rounded-full text-xs font-semibold ${
                        report.type === 'anomaly' ? 'bg-red-100 text-red-800' :
                        report.type === 'blockchain' ? 'bg-purple-100 text-purple-800' :
                        'bg-blue-100 text-blue-800'
                      }`}>
                        {report.type?.toUpperCase() || 'UNKNOWN'}
                      </span>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      {new Date(report.generated_at || Date.now()).toLocaleString()}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                      {report.size || 'N/A'}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm font-medium">
                      <button
                        onClick={() => downloadReport(report)}
                        className="text-blue-600 hover:text-blue-900 mr-4"
                      >
                        Download
                      </button>
                      <button className="text-green-600 hover:text-green-900">
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Mock Data Section for Development */}
      <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-6">
        <h3 className="text-lg font-semibold text-yellow-800 mb-2">Development Note</h3>
        <p className="text-yellow-700 text-sm">
          This is a mock interface. In production, connect to your backend API to generate 
          actual PDF/CSV reports from your IoT data pipeline.
        </p>
      </div>
    </div>
  );
};

export default Reports;