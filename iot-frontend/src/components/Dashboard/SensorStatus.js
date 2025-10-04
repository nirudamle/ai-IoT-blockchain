import React, { useState, useEffect } from 'react';
import { useSocket } from '../../hooks/useWebSocket';

const SensorStatus = () => {
  const { socket } = useSocket();
  const [sensors, setSensors] = useState({});

  useEffect(() => {
    if (!socket) return;

    const handleSensorUpdate = (data) => {
      setSensors(prev => ({
        ...prev,
        [data.sensor_id]: {
          ...data,
          lastUpdate: new Date().toLocaleTimeString(),
        }
      }));
    };

    socket.on('sensor_update', handleSensorUpdate);

    return () => {
      socket.off('sensor_update', handleSensorUpdate);
    };
  }, [socket]);

  const sensorList = Object.values(sensors);

  const getStatusColor = (status) => {
    switch (status) {
      case 'normal':
        return 'bg-green-100 text-green-800 border-green-200';
      case 'anomaly':
        return 'bg-red-100 text-red-800 border-red-200';
      case 'recovery':
        return 'bg-yellow-100 text-yellow-800 border-yellow-200';
      default:
        return 'bg-gray-100 text-gray-800 border-gray-200';
    }
  };

  const getStatusIcon = (status) => {
    switch (status) {
      case 'normal':
        return '✅';
      case 'anomaly':
        return '🚨';
      case 'recovery':
        return '🔄';
      default:
        return '❓';
    }
  };

  return (
    <div className="bg-white rounded-lg shadow-lg p-6">
      <h2 className="text-xl font-bold mb-4 text-gray-800">Sensor Status Overview</h2>
      
      {sensorList.length === 0 ? (
        <div className="text-center py-8 text-gray-500">
          <div className="loading-spinner mx-auto mb-4"></div>
          <p>Waiting for sensor data...</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {sensorList.map(sensor => (
            <div
              key={sensor.sensor_id}
              className={`border rounded-lg p-4 transition-all duration-300 hover:shadow-md ${getStatusColor(sensor.status)}`}
            >
              <div className="flex justify-between items-start mb-2">
                <div>
                  <h3 className="font-semibold text-lg">Sensor {sensor.sensor_id}</h3>
                  <p className="text-sm opacity-75">MoteID: {sensor.moteid}</p>
                </div>
                <div className="text-2xl">
                  {getStatusIcon(sensor.status)}
                </div>
              </div>
              
              <div className="grid grid-cols-2 gap-2 text-sm mb-3">
                <div>
                  <span className="font-medium">Temp:</span> {sensor.temperature}°C
                </div>
                <div>
                  <span className="font-medium">Voltage:</span> {sensor.voltage}V
                </div>
                <div>
                  <span className="font-medium">Humidity:</span> {sensor.humidity}%
                </div>
                <div>
                  <span className="font-medium">Light:</span> {sensor.light} lux
                </div>
              </div>
              
              <div className="flex justify-between items-center text-xs">
                <span className={`px-2 py-1 rounded-full font-medium ${
                  sensor.status === 'normal' ? 'bg-green-200' :
                  sensor.status === 'anomaly' ? 'bg-red-200' : 'bg-yellow-200'
                }`}>
                  {sensor.status?.toUpperCase() || 'UNKNOWN'}
                </span>
                <span className="text-gray-500">
                  Epoch: {sensor.epoch}
                </span>
              </div>
              
              <div className="text-xs text-gray-500 mt-2">
                Last update: {sensor.lastUpdate}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export default SensorStatus;