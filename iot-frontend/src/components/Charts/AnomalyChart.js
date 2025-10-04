import React, { useState, useEffect } from 'react';
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  Scatter,
  ComposedChart,
} from 'recharts';

const AnomalyChart = ({ sensorId }) => {
  const [chartData, setChartData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedMetric, setSelectedMetric] = useState('temperature');

  useEffect(() => {
    fetchChartData();
    // Refresh every 10 seconds
    const interval = setInterval(fetchChartData, 10000);
    return () => clearInterval(interval);
  }, [sensorId]);

  const fetchChartData = async () => {
    try {
      setLoading(true);
      setError(null);

      // Use the new chart-data endpoint with sensor ID
      const url = sensorId 
        ? `http://localhost:3001/api/chart-data/${sensorId}?limit=50`
        : `http://localhost:3001/api/sensor-data?limit=50`;

      console.log('Fetching chart data from:', url);

      const response = await fetch(url);
      
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }

      const data = await response.json();
      console.log('Received chart data:', data);

      if (!data || data.length === 0) {
        setError('No data available for this sensor');
        setChartData([]);
        setLoading(false);
        return;
      }

      // Process data for chart
      const processedData = data.map((item, index) => ({
        index: index,
        epoch: item.epoch,
        temperature: parseFloat(item.temperature) || 0,
        humidity: parseFloat(item.humidity) || 0,
        light: parseFloat(item.light) || 0,
        voltage: parseFloat(item.voltage) || 0,
        isAnomaly: item.status === 'anomaly' || item.rf_prediction === 1,
        status: item.status,
        timestamp: item.timestamp,
      }));

      console.log('Processed chart data:', processedData);
      setChartData(processedData);
      setLoading(false);

    } catch (err) {
      console.error('Error fetching chart data:', err);
      setError(err.message);
      setLoading(false);
    }
  };

  // Custom tooltip
  const CustomTooltip = ({ active, payload }) => {
    if (active && payload && payload.length) {
      const data = payload[0].payload;
      return (
        <div className="bg-white p-3 border border-gray-300 rounded shadow-lg">
          <p className="font-semibold text-sm mb-1">
            {data.timestamp ? new Date(data.timestamp).toLocaleString() : `Point ${data.index}`}
          </p>
          <p className="text-xs">Epoch: {data.epoch}</p>
          <div className="mt-2 space-y-1">
            <p className="text-xs">🌡️ Temp: <span className="font-semibold">{data.temperature.toFixed(2)}°C</span></p>
            <p className="text-xs">💧 Humidity: <span className="font-semibold">{data.humidity.toFixed(2)}%</span></p>
            <p className="text-xs">💡 Light: <span className="font-semibold">{data.light.toFixed(2)} lux</span></p>
            <p className="text-xs">⚡ Voltage: <span className="font-semibold">{data.voltage.toFixed(2)}V</span></p>
          </div>
          {data.isAnomaly && (
            <p className="text-xs mt-2 text-red-600 font-bold">⚠️ ANOMALY</p>
          )}
        </div>
      );
    }
    return null;
  };

  // Get anomaly points for scatter overlay
  const getAnomalyPoints = () => {
    return chartData
      .filter(d => d.isAnomaly)
      .map(d => ({
        index: d.index,
        [selectedMetric]: d[selectedMetric],
        temperature: d.temperature,
        humidity: d.humidity,
        light: d.light,
        voltage: d.voltage,
      }));
  };

  const metrics = [
    { key: 'temperature', label: 'Temperature (°C)', color: '#3b82f6' },
    { key: 'humidity', label: 'Humidity (%)', color: '#10b981' },
    { key: 'light', label: 'Light (lux)', color: '#f59e0b' },
    { key: 'voltage', label: 'Voltage (V)', color: '#8b5cf6' },
  ];

  if (loading) {
    return (
      <div className="bg-white rounded-lg shadow p-6">
        <h2 className="text-xl font-bold mb-4">Anomaly Trends</h2>
        <div className="flex items-center justify-center h-96">
          <div className="text-gray-500">Loading chart data...</div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-white rounded-lg shadow p-6">
        <h2 className="text-xl font-bold mb-4">Anomaly Trends</h2>
        <div className="flex flex-col items-center justify-center h-96">
          <div className="text-red-500 mb-2">Error: {error}</div>
          <button
            onClick={fetchChartData}
            className="px-4 py-2 bg-blue-500 text-white rounded hover:bg-blue-600"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (chartData.length === 0) {
    return (
      <div className="bg-white rounded-lg shadow p-6">
        <h2 className="text-xl font-bold mb-4">Anomaly Trends</h2>
        <div className="flex flex-col items-center justify-center h-96">
          <div className="text-gray-500 mb-2">
            No data available {sensorId ? `for Sensor ${sensorId}` : ''}
          </div>
          <button
            onClick={fetchChartData}
            className="px-4 py-2 bg-blue-500 text-white rounded hover:bg-blue-600"
          >
            Refresh
          </button>
        </div>
      </div>
    );
  }

  const anomalyPoints = getAnomalyPoints();
  const selectedMetricData = metrics.find(m => m.key === selectedMetric);

  return (
    <div className="bg-white rounded-lg shadow p-6">
      <div className="flex justify-between items-center mb-4">
        <h2 className="text-xl font-bold">
          Anomaly Trends {sensorId && `- Sensor ${sensorId}`}
        </h2>
        <button
          onClick={fetchChartData}
          className="px-3 py-1 text-sm bg-blue-500 text-white rounded hover:bg-blue-600"
        >
          Refresh
        </button>
      </div>

      {/* Metric selector */}
      <div className="flex gap-2 mb-4 flex-wrap">
        {metrics.map(metric => (
          <button
            key={metric.key}
            onClick={() => setSelectedMetric(metric.key)}
            className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
              selectedMetric === metric.key
                ? 'bg-blue-500 text-white'
                : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
            }`}
          >
            {metric.label}
          </button>
        ))}
      </div>

      {/* Chart */}
      <ResponsiveContainer width="100%" height={400}>
        <ComposedChart data={chartData}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis
            dataKey="index"
            label={{ value: 'Time Sequence', position: 'insideBottom', offset: -5 }}
          />
          <YAxis
            label={{ value: selectedMetricData.label, angle: -90, position: 'insideLeft' }}
          />
          <Tooltip content={<CustomTooltip />} />
          <Legend />

          {/* Main line */}
          <Line
            type="monotone"
            dataKey={selectedMetric}
            stroke={selectedMetricData.color}
            strokeWidth={2}
            dot={false}
            name={selectedMetricData.label}
          />

          {/* Anomaly points as red scatter */}
          {anomalyPoints.length > 0 && (
            <Scatter
              data={anomalyPoints}
              dataKey={selectedMetric}
              fill="red"
              shape="cross"
              name="Anomaly Points"
              isAnimationActive={false}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>

      {/* Stats */}
      <div className="mt-4 grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
        <div className="bg-blue-50 p-3 rounded">
          <div className="text-gray-600">Total Points</div>
          <div className="text-xl font-bold">{chartData.length}</div>
        </div>
        <div className="bg-red-50 p-3 rounded">
          <div className="text-gray-600">Anomalies</div>
          <div className="text-xl font-bold text-red-600">{anomalyPoints.length}</div>
        </div>
        <div className="bg-green-50 p-3 rounded">
          <div className="text-gray-600">Normal</div>
          <div className="text-xl font-bold text-green-600">
            {chartData.length - anomalyPoints.length}
          </div>
        </div>
        <div className="bg-purple-50 p-3 rounded">
          <div className="text-gray-600">Anomaly Rate</div>
          <div className="text-xl font-bold text-purple-600">
            {chartData.length > 0 ? ((anomalyPoints.length / chartData.length) * 100).toFixed(1) : 0}%
          </div>
        </div>
      </div>
    </div>
  );
};

export default AnomalyChart;