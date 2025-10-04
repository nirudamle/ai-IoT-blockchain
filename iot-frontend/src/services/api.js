import axios from 'axios';

const API_BASE_URL = 'http://localhost:3001/api';

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 10000,
});

export const blockchainService = {
  getRecentTransactions: async () => {
    try {
      const response = await api.get('/transactions');
      return response.data;
    } catch (error) {
      console.error('Error fetching transactions:', error);
      // Return mock data for development
      return [
        {
          tx_hash: '0x1a2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p7q8r9s0t1u2v3w4x5y6z7a8b9c0d',
          sensor_id: 'sensor-1',
          epoch: 1234567890,
          status: 'anomaly',
          timestamp: new Date().toISOString(),
        },
        {
          tx_hash: '0x2b3c4d5e6f7g8h9i0j1k2l3m4n5o6p7q8r9s0t1u2v3w4x5y6z7a8b9c0e',
          sensor_id: 'sensor-2',
          epoch: 1234567891,
          status: 'normal',
          timestamp: new Date().toISOString(),
        }
      ];
    }
  },
};

export const reportService = {
  getReports: async () => {
    try {
      const response = await api.get('/reports');
      return response.data;
    } catch (error) {
      console.error('Error fetching reports:', error);
      return [];
    }
  },
  
  generateReport: async (type, params = {}) => {
    try {
      const response = await api.post('/reports/generate', { type, params });
      return response.data;
    } catch (error) {
      console.error('Error generating report:', error);
      return null;
    }
  },
};

export const sensorService = {
  getSensorData: async (sensorId) => {
    try {
      const response = await api.get(`/sensor/${sensorId}/data`);
      return response.data;
    } catch (error) {
      console.error('Error fetching sensor data:', error);
      return [];
    }
  },
  
  getAllSensors: async () => {
    try {
      const response = await api.get('/sensors');
      return response.data;
    } catch (error) {
      console.error('Error fetching sensors:', error);
      return [];
    }
  },
};

export default api;