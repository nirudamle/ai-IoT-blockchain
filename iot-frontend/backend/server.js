import express from 'express';
import http from 'http';
import { Server } from 'socket.io';
import cors from 'cors';
import { MongoClient } from 'mongodb';
import Web3 from 'web3';
import crypto from 'crypto';

const app = express();
const server = http.createServer(app);
const io = new Server(server, {
  cors: {
    origin: "http://localhost:3000",
    methods: ["GET", "POST"]
  }
});

app.use(cors());
app.use(express.json());

// CRITICAL: Add your encryption key from config.yaml
// This should match the base64 key in your Python config
const ENCRYPTION_KEY = process.env.ENCRYPTION_KEY || 'Va/S7uUTwAIsZvFnmRMrrT923K39E6PKK+fQdzfqHQc=';

// MongoDB connection
const mongoClient = new MongoClient('mongodb://localhost:27017');
let db;

async function connectDB() {
  try {
    await mongoClient.connect();
    db = mongoClient.db('new_data');
    console.log('Connected to MongoDB');
    
    await db.collection('incomingdata').createIndex({ "timestamp": -1 });
    await db.collection('incomingdata').createIndex({ "sensor_id": 1 });
    await db.collection('incomingdata').createIndex({ "enc": 1 });
    
  } catch (error) {
    console.error('MongoDB connection error:', error);
  }
}

// ========== DECRYPTION FUNCTION ==========
function decryptSensorData(encData, aad = null) {
  try {
    // Decode the base64 encryption key
    const key = Buffer.from(ENCRYPTION_KEY, 'base64');
    
    // Decode encrypted components
    const nonce = Buffer.from(encData.nonce, 'base64');
    const ciphertext = Buffer.from(encData.ciphertext, 'base64');
    const tag = Buffer.from(encData.tag, 'base64');
    
    // Combine ciphertext and tag (AES-GCM format)
    const combined = Buffer.concat([ciphertext, tag]);
    
    // Create decipher
    const decipher = crypto.createDecipheriv('aes-256-gcm', key, nonce);
    
    // Set auth tag
    decipher.setAuthTag(tag);
    
    // Add AAD if provided (optional for verification)
    if (aad) {
      decipher.setAAD(Buffer.from(aad));
    }
    
    // Decrypt
    let decrypted = decipher.update(ciphertext);
    decrypted = Buffer.concat([decrypted, decipher.final()]);
    
    // Parse JSON
    const result = JSON.parse(decrypted.toString('utf8'));
    console.log('Decryption successful');
    return result;
    
  } catch (error) {
    console.error('Decryption error:', error.message);
    return null;
  }
}

// WebSocket connections for real-time data
io.on('connection', (socket) => {
  console.log('Client connected:', socket.id);

  sendSystemStats(socket);

  const statsInterval = setInterval(() => sendSystemStats(socket), 5000);
  const sensorInterval = setInterval(() => sendLatestSensorData(socket), 2000);

  socket.on('disconnect', () => {
    console.log('Client disconnected:', socket.id);
    clearInterval(statsInterval);
    clearInterval(sensorInterval);
  });
});

async function sendSystemStats(socket) {
  try {
    const stats = await calculateSystemStats();
    socket.emit('system_stats', stats);
  } catch (error) {
    console.error('Error sending system stats:', error);
  }
}

async function sendLatestSensorData(socket) {
  try {
    const sensors = await db.collection('incomingdata')
      .find({ enc: { $exists: true } })
      .sort({ timestamp: -1 })
      .limit(10)
      .toArray();
    
    // Decrypt each sensor reading before sending
    sensors.forEach(sensor => {
      if (sensor.enc) {
        const aad = `${sensor.sensor_id}|${sensor.epoch}`;
        const decrypted = decryptSensorData(sensor.enc, aad);
        
        if (decrypted) {
          const decryptedSensor = {
            ...sensor,
            temperature: decrypted.temperature,
            humidity: decrypted.humidity,
            light: decrypted.light,
            voltage: decrypted.voltage
          };
          socket.emit('sensor_update', decryptedSensor);
        }
      }
    });
  } catch (error) {
    console.error('Error sending sensor updates:', error);
  }
}

async function calculateSystemStats() {
  try {
    const totalSensors = await db.collection('incomingdata')
      .distinct('sensor_id', { enc: { $exists: true } });
    
    const anomaliesDetected = await db.collection('incomingdata')
      .countDocuments({ 
        status: 'anomaly',
        enc: { $exists: true }
      });
    
    const blockchainCommits = await db.collection('incomingdata').countDocuments();
    
    const mongoWrites = await db.collection('incomingdata')
      .countDocuments({ 
        enc: { $exists: true },
        fields_encrypted: { $exists: true }
      });

    return {
      totalSensors: totalSensors.length,
      activeConnections: io.engine.clientsCount,
      anomaliesDetected,
      blockchainCommits,
      mongoWrites,
      lastUpdate: new Date().toISOString()
    };
  } catch (error) {
    console.error('Error calculating stats:', error);
    return {
      totalSensors: 0,
      activeConnections: io.engine.clientsCount,
      anomaliesDetected: 0,
      blockchainCommits: 0,
      mongoWrites: 0,
      lastUpdate: new Date().toISOString()
    };
  }
}

// ========== REST API ROUTES WITH DECRYPTION ==========

// Get all blockchain transactions (DECRYPTED)
app.get('/api/transactions', async (req, res) => {
  try {
    const transactions = await db.collection('incomingdata')
      .find({ enc: { $exists: true } })
      .sort({ timestamp: -1 })
      .limit(50)
      .toArray();
    
    // Decrypt each transaction
    const decryptedTransactions = transactions.map(tx => {
      if (tx.enc) {
        const aad = `${tx.sensor_id}|${tx.epoch}`;
        const decrypted = decryptSensorData(tx.enc, aad);
        
        if (decrypted) {
          return {
            ...tx,
            temperature: decrypted.temperature,
            humidity: decrypted.humidity,
            light: decrypted.light,
            voltage: decrypted.voltage
          };
        }
      }
      return tx;
    });
    
    res.json(decryptedTransactions);
  } catch (error) {
    console.error('Error fetching transactions:', error);
    res.status(500).json({ error: error.message });
  }
});

// Get encrypted sensor data for specific sensor (DECRYPTED)
app.get('/api/sensor/:id/data', async (req, res) => {
  try {
    const data = await db.collection('incomingdata')
      .find({ 
        sensor_id: req.params.id,
        enc: { $exists: true }
      })
      .sort({ timestamp: -1 })
      .limit(100)
      .toArray();
    
    // Decrypt sensor values
    const decryptedData = data.map(record => {
      if (record.enc) {
        const aad = `${record.sensor_id}|${record.epoch}`;
        const decrypted = decryptSensorData(record.enc, aad);
        
        if (decrypted) {
          return {
            ...record,
            temperature: decrypted.temperature,
            humidity: decrypted.humidity,
            light: decrypted.light,
            voltage: decrypted.voltage
          };
        }
      }
      return record;
    });
    
    res.json(decryptedData);
  } catch (error) {
    console.error('Error fetching sensor data:', error);
    res.status(500).json({ error: error.message });
  }
});

// Get all sensors
app.get('/api/sensors', async (req, res) => {
  try {
    const sensors = await db.collection('incomingdata')
      .distinct('sensor_id', { enc: { $exists: true } });
    res.json(sensors.map(id => ({ id, name: `Sensor ${id}` })));
  } catch (error) {
    console.error('Error fetching sensors:', error);
    res.status(500).json({ error: error.message });
  }
});

// Get all encrypted sensor data (DECRYPTED)
app.get('/api/sensor-data', async (req, res) => {
  try {
    const data = await db.collection('incomingdata')
      .find({ enc: { $exists: true } })
      .sort({ timestamp: -1 })
      .limit(100)
      .toArray();
    
    // Decrypt all sensor values
    const decryptedData = data.map(record => {
      if (record.enc) {
        const aad = `${record.sensor_id}|${record.epoch}`;
        const decrypted = decryptSensorData(record.enc, aad);
        
        if (decrypted) {
          return {
            ...record,
            temperature: decrypted.temperature,
            humidity: decrypted.humidity,
            light: decrypted.light,
            voltage: decrypted.voltage
          };
        }
      }
      return record;
    });
    
    res.json(decryptedData);
  } catch (error) {
    console.error('Error fetching sensor data:', error);
    res.status(500).json({ error: error.message });
  }
});

// NEW: Get chart data for graphs
app.get('/api/chart-data/:sensor_id', async (req, res) => {
  try {
    const { sensor_id } = req.params;
    const limit = parseInt(req.query.limit) || 50;
    
    const data = await db.collection('incomingdata')
      .find({ 
        sensor_id: sensor_id,
        enc: { $exists: true }
      })
      .sort({ epoch: 1 })
      .limit(limit)
      .toArray();
    
    // Decrypt and format for charts
    const chartData = data.map(record => {
      if (record.enc) {
        const aad = `${record.sensor_id}|${record.epoch}`;
        const decrypted = decryptSensorData(record.enc, aad);
        
        if (decrypted) {
          return {
            timestamp: record.timestamp,
            epoch: record.epoch,
            temperature: decrypted.temperature,
            humidity: decrypted.humidity,
            light: decrypted.light,
            voltage: decrypted.voltage,
            status: record.status
          };
        }
      }
      return null;
    }).filter(Boolean);
    
    res.json(chartData);
  } catch (error) {
    console.error('Error fetching chart data:', error);
    res.status(500).json({ error: error.message });
  }
});

// Receive sensor data from processor
app.post('/api/sensor-data', async (req, res) => {
  try {
    const sensorData = { 
      ...req.body, 
      received_at: new Date()
    };
    
    io.emit('sensor_data_update', sensorData);
    console.log(`Frontend real-time update sent for sensor ${sensorData.sensor_id}`);
    
    res.status(200).json({ 
      success: true, 
      message: 'Sensor data sent to frontend for real-time display'
    });
  } catch (err) {
    console.error('Error processing sensor data:', err);
    res.status(500).json({ error: err.message });
  }
});

// Receive blockchain commits
app.post('/api/blockchain-commit', async (req, res) => {
  try {
    const txData = { 
      ...req.body, 
      received_at: new Date()
    };
    
    io.emit('blockchain_tx_update', txData);
    console.log(`Blockchain real-time update sent: ${txData.tx_hash}`);
    
    res.status(200).json({ 
      success: true, 
      message: 'Blockchain data sent to frontend for real-time display'
    });
  } catch (err) {
    console.error('Error processing blockchain data:', err);
    res.status(500).json({ error: err.message });
  }
});

// Dashboard stats
app.get('/api/dashboard-stats', async (req, res) => {
  try {
    const stats = await calculateSystemStats();
    res.json(stats);
  } catch (error) {
    console.error('Error fetching dashboard stats:', error);
    res.status(500).json({ error: error.message });
  }
});

// Get reports
app.get('/api/reports', async (req, res) => {
  try {
    const reports = await db.collection('reports')
      .find()
      .sort({ created_at: -1 })
      .toArray();
    res.json(reports);
  } catch (error) {
    console.error('Error fetching reports:', error);
    res.status(500).json({ error: error.message });
  }
});

// Generate report
app.post('/api/reports/generate', async (req, res) => {
  try {
    const { type, params } = req.body;
    const report = {
      id: `report-${Date.now()}`,
      type,
      params,
      generated_at: new Date(),
      status: 'completed',
      data: { message: `Mock ${type} report data` }
    };
    
    await db.collection('reports').insertOne(report);
    res.json(report);
  } catch (error) {
    console.error('Error generating report:', error);
    res.status(500).json({ error: error.message });
  }
});

// Health check
app.get('/api/health', (req, res) => {
  res.json({ 
    status: 'OK', 
    timestamp: new Date().toISOString(),
    mongo: db ? 'connected' : 'disconnected',
    encryption: ENCRYPTION_KEY !== 'YOUR_BASE64_ENCRYPTION_KEY_HERE' ? 'configured' : 'NOT CONFIGURED',
    description: 'Backend with decryption support'
  });
});

// Debug endpoint
app.get('/api/debug/counts', async (req, res) => {
  try {
    const totalDocuments = await db.collection('incomingdata').countDocuments();
    const encryptedDocuments = await db.collection('incomingdata').countDocuments({ 
      enc: { $exists: true } 
    });
    const rawDocuments = totalDocuments - encryptedDocuments;
    
    res.json({
      totalMongoDocuments: totalDocuments,
      encryptedDocuments: encryptedDocuments,
      rawDocuments: rawDocuments,
      encryptionConfigured: ENCRYPTION_KEY !== 'YOUR_BASE64_ENCRYPTION_KEY_HERE',
      ratio: {
        encryptedToTotal: totalDocuments > 0 ? ((encryptedDocuments / totalDocuments) * 100).toFixed(1) + '%' : 'N/A'
      }
    });
  } catch (error) {
    console.error('Error getting debug counts:', error);
    res.status(500).json({ error: error.message });
  }
});

// Test decryption endpoint
app.get('/api/test-decrypt', async (req, res) => {
  try {
    const sample = await db.collection('incomingdata')
      .findOne({ enc: { $exists: true } });
    
    if (!sample) {
      return res.json({ error: 'No encrypted data found' });
    }
    
    const aad = `${sample.sensor_id}|${sample.epoch}`;
    const decrypted = decryptSensorData(sample.enc, aad);
    
    res.json({
      success: decrypted !== null,
      encrypted: sample.enc,
      decrypted: decrypted,
      sensor_id: sample.sensor_id
    });
  } catch (error) {
    res.status(500).json({ error: error.message });
  }
});

const PORT = process.env.PORT || 3001;

connectDB().then(() => {
  server.listen(PORT, () => {
    console.log(`Server running on port ${PORT}`);
    console.log(`API available at http://localhost:${PORT}/api`);
    console.log(`WebSocket server ready for real-time updates`);
    console.log(`Decryption: ${ENCRYPTION_KEY !== 'YOUR_BASE64_ENCRYPTION_KEY_HERE' ? 'ENABLED' : 'NOT CONFIGURED - UPDATE ENCRYPTION_KEY!'}`);
    console.log(`Test decryption at: http://localhost:${PORT}/api/test-decrypt`);
  });
});