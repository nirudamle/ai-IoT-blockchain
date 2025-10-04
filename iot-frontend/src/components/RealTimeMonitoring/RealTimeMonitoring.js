import React, { useState, useEffect } from 'react';
import { io } from 'socket.io-client';
import SensorCard from './SensorCard';
import DataTable from './DataTable';

const RealTimeMonitoring = () => {
  const [sensors, setSensors] = useState({});
  const [selectedSensor, setSelectedSensor] = useState(null);

  useEffect(() => {
    const socket = io('http://localhost:3001');
    
    socket.on('sensor_update', (data) => {
      setSensors(prev => ({
        ...prev,
        [data.sensor_id]: data
      }));
    });

    return () => socket.disconnect();
  }, []);

  const sensorList = Object.values(sensors);

  return (
    <div className="space-y-6">
      <div className="text-center">
        <h1 className="text-3xl font-bold text-gray-800 mb-2">Real-time Sensor Monitoring</h1>
        <p className="text-gray-600">Live data from all connected IoT sensors</p>
      </div>

      {/* Sensor Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
        {sensorList.map(sensor => (
          <SensorCard
            key={sensor.sensor_id}
            sensor={sensor}
            isSelected={selectedSensor === sensor.sensor_id}
            onSelect={() => setSelectedSensor(
              selectedSensor === sensor.sensor_id ? null : sensor.sensor_id
            )}
          />
        ))}
      </div>

      {/* Data Table */}
      <div className="bg-white rounded-lg shadow-lg">
        <DataTable data={sensorList} />
      </div>

      {/* Selected Sensor Details */}
      {selectedSensor && sensors[selectedSensor] && (
        <div className="bg-white rounded-lg shadow-lg p-6">
          <h3 className="text-xl font-bold mb-4">Sensor {selectedSensor} Details</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <DetailItem label="Temperature" value={`${sensors[selectedSensor].temperature}°C`} />
            <DetailItem label="Humidity" value={`${sensors[selectedSensor].humidity}%`} />
            <DetailItem label="Light" value={`${sensors[selectedSensor].light} lux`} />
            <DetailItem label="Voltage" value={`${sensors[selectedSensor].voltage}V`} />
            <DetailItem label="Status" value={sensors[selectedSensor].status} />
            <DetailItem label="Epoch" value={sensors[selectedSensor].epoch} />
            <DetailItem label="Last Update" value={new Date(sensors[selectedSensor].timestamp).toLocaleString()} />
          </div>
        </div>
      )}
    </div>
  );
};

const DetailItem = ({ label, value }) => (
  <div className="text-center p-3 bg-gray-50 rounded-lg">
    <div className="text-sm text-gray-600">{label}</div>
    <div className="text-lg font-semibold text-gray-800">{value}</div>
  </div>
);

export default RealTimeMonitoring;