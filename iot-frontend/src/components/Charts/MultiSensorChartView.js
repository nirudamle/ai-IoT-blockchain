import React, { useState, useEffect } from 'react';
import AnomalyChart from './AnomalyChart';

const MultiSensorChartView = () => {
  const [sensors, setSensors] = useState([]);
  const [selectedSensor, setSelectedSensor] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetchSensors();
  }, []);

  const fetchSensors = async () => {
    try {
      const response = await fetch('http://localhost:3001/api/sensors');
      const data = await response.json();
      
      console.log('Available sensors:', data);
      setSensors(data);
      
      // Auto-select first sensor if available
      if (data.length > 0 && !selectedSensor) {
        setSelectedSensor(data[0].id);
      }
      
      setLoading(false);
    } catch (error) {
      console.error('Error fetching sensors:', error);
      setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="bg-white rounded-lg shadow p-6">
        <div className="text-gray-500">Loading sensors...</div>
      </div>
    );
  }

  if (sensors.length === 0) {
    return (
      <div className="bg-white rounded-lg shadow p-6">
        <h2 className="text-xl font-bold mb-4">Anomaly Trends</h2>
        <div className="text-gray-500">
          No sensors found. Make sure your IoT simulation is running and data is being sent.
        </div>
        <button
          onClick={fetchSensors}
          className="mt-4 px-4 py-2 bg-blue-500 text-white rounded hover:bg-blue-600"
        >
          Refresh Sensors
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Sensor selector */}
      <div className="bg-white rounded-lg shadow p-4">
        <h3 className="text-lg font-semibold mb-3">Select Sensor</h3>
        <div className="flex flex-wrap gap-2">
          {sensors.map(sensor => (
            <button
              key={sensor.id}
              onClick={() => setSelectedSensor(sensor.id)}
              className={`px-4 py-2 rounded font-medium transition-colors ${
                selectedSensor === sensor.id
                  ? 'bg-blue-500 text-white'
                  : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
              }`}
            >
              Sensor {sensor.id}
            </button>
          ))}
          <button
            onClick={() => setSelectedSensor(null)}
            className={`px-4 py-2 rounded font-medium transition-colors ${
              selectedSensor === null
                ? 'bg-blue-500 text-white'
                : 'bg-gray-200 text-gray-700 hover:bg-gray-300'
            }`}
          >
            All Sensors
          </button>
        </div>
      </div>

      {/* Chart for selected sensor */}
      <AnomalyChart sensorId={selectedSensor} />
    </div>
  );
};

export default MultiSensorChartView;