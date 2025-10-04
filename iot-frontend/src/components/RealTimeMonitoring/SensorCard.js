import React from 'react';

const SensorCard = ({ sensor, isSelected, onSelect }) => {
  // Determine if this is an anomaly from either field
  const isAnomaly = sensor.status === 'anomaly' || sensor.rf_prediction === 1;
  
  const getStatusColor = (status, rfPrediction) => {
    // Check both status field and rf_prediction
    if (status === 'anomaly' || rfPrediction === 1) {
      return 'border-red-400 bg-red-50';
    }
    if (status === 'normal' || rfPrediction === 0) {
      return 'border-green-400 bg-green-50';
    }
    return 'border-gray-400 bg-gray-50';
  };

  const getValueColor = (type, value) => {
    if (type === 'voltage') {
      return value < 2.33 ? 'text-red-600 font-bold' : 'text-green-600';
    }
    if (type === 'temperature') {
      return (value < 10 || value > 35) ? 'text-red-600 font-bold' : 'text-green-600';
    }
    return 'text-gray-700';
  };

  // Determine display status
  const displayStatus = isAnomaly ? 'anomaly' : 'normal';

  return (
    <div
      className={`border-2 rounded-lg p-4 cursor-pointer transition-all duration-200 hover:shadow-lg ${
        isSelected ? 'ring-2 ring-blue-500 ring-opacity-50 ' : ''
      } ${getStatusColor(sensor.status, sensor.rf_prediction)}`}
      onClick={onSelect}
    >
      <div className="flex justify-between items-start mb-3">
        <div>
          <h3 className="font-bold text-lg text-gray-800">Sensor {sensor.sensor_id}</h3>
          <p className="text-sm text-gray-600">Mote ID: {sensor.moteid}</p>
        </div>
        <div className={`px-2 py-1 rounded text-xs font-semibold ${
          isAnomaly ? 'bg-red-200 text-red-800' : 'bg-green-200 text-green-800'
        }`}>
          {displayStatus.toUpperCase()}
        </div>
      </div>

      <div className="space-y-2">
        <div className="flex justify-between items-center">
          <span className="text-sm text-gray-600">Temperature:</span>
          <span className={`font-semibold ${getValueColor('temperature', sensor.temperature)}`}>
            {sensor.temperature?.toFixed(2) || 'N/A'}°C
          </span>
        </div>
        
        <div className="flex justify-between items-center">
          <span className="text-sm text-gray-600">Humidity:</span>
          <span className={`font-semibold ${getValueColor('humidity', sensor.humidity)}`}>
            {sensor.humidity?.toFixed(2) || 'N/A'}%
          </span>
        </div>
        
        <div className="flex justify-between items-center">
          <span className="text-sm text-gray-600">Light:</span>
          <span className={`font-semibold ${getValueColor('light', sensor.light)}`}>
            {sensor.light?.toFixed(2) || 'N/A'} lux
          </span>
        </div>
        
        <div className="flex justify-between items-center">
          <span className="text-sm text-gray-600">Voltage:</span>
          <span className={`font-semibold ${getValueColor('voltage', sensor.voltage)}`}>
            {sensor.voltage?.toFixed(2) || 'N/A'}V
          </span>
        </div>
      </div>

      <div className="mt-3 pt-3 border-t border-gray-200">
        <div className="flex justify-between text-xs text-gray-500">
          <span>Epoch: {sensor.epoch}</span>
          <span>{sensor.timestamp ? new Date(sensor.timestamp).toLocaleTimeString() : 'N/A'}</span>
        </div>
      </div>

      {isAnomaly && (
        <div className="mt-2 px-2 py-1 bg-red-100 border border-red-300 rounded text-xs text-red-700 text-center font-semibold">
          ⚠️ ANOMALY DETECTED
        </div>
      )}

      {/* Debug info - remove in production */}
      {process.env.NODE_ENV === 'development' && (
        <div className="mt-2 text-xs text-gray-400 font-mono">
          RF: {sensor.rf_prediction} | Status: {sensor.status} | Source: {sensor.source}
        </div>
      )}
    </div>
  );
};

export default SensorCard;