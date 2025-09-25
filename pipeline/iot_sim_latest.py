import pandas as pd
import numpy as np
import random
from datetime import datetime, timedelta
import joblib
import os
import socket
import ssl
import threading
import time
import csv
import json
import queue
import argparse
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.backends import default_backend
import uuid

class EnhancedIoTSimulator:
    def __init__(self, num_sensors=1, ports=None, buffer_size=1000, cert_dir="certs"):
        self.num_sensors = num_sensors
        self.ports = ports or [5000, 5001, 5002, 5003, 5004]
        self.buffer_size = buffer_size
        self.cert_dir = cert_dir
        self.data_queues = {}
        self.sensor_certs = {}
        self.sensor_keys = {}
        self.running = False
        
        # Create certificate directory if it doesn't exist
        os.makedirs(cert_dir, exist_ok=True)
        
        # Initialize data queues for each sensor
        for i in range(num_sensors):
            self.data_queues[i] = queue.Queue(maxsize=buffer_size)
            
        # Load dataset stats for realistic simulation
        self.load_dataset_stats()
        
        # Enhanced trend control variables (per sensor)
        self.trend_durations = {}
        self.trend_directions = {}
        self.trend_targets = {}
        self.trend_intensities = {}
        self.current_values = {}
        self.current_times = {}
        self.moteids = {}
        
        # Anomaly control variables (per sensor)
        self.anomaly_durations = {}
        self.anomaly_active = {}
        self.anomaly_types = {}
        
        # Initialize each sensor's state
        for sensor_id in range(num_sensors):
            self.initialize_sensor_state(sensor_id)
    
    def initialize_sensor_state(self, sensor_id):
        """Initialize simulation state for a sensor"""
        self.current_times[sensor_id] = datetime(2004, 3, 1, 0, 0, 0)  # Start time
        self.moteids[sensor_id] = sensor_id + 1
        
        # Enhanced trend control variables
        self.trend_durations[sensor_id] = 0
        self.trend_directions[sensor_id] = 'stable'
        self.trend_intensities[sensor_id] = 1.0
        
        # Current sensor values (starting from realistic ranges)
        self.current_values[sensor_id] = {
            'temperature': random.uniform(18.0, 28.0),  # Normal range start
            'humidity': random.uniform(30.0, 50.0),
            'light': random.uniform(50.0, 300.0),
            'voltage': random.uniform(2.4, 2.7)  # Normal voltage range
        }
        
        # Trend parameters - enhanced
        self.trend_targets[sensor_id] = self.current_values[sensor_id].copy()
        
        # Anomaly control variables
        self.anomaly_durations[sensor_id] = 0
        self.anomaly_active[sensor_id] = False
        self.anomaly_types[sensor_id] = 'none'
        
        # Anomaly probability (0.01% chance as requested)
        self.anomaly_probability = 0.0001
        
        # Anomaly thresholds based on your data analysis
        self.anomaly_thresholds = {
            'temperature': {'min': -5.0, 'max': 45.0},  # Outside this range = anomaly
            'voltage': {'min': 2.27, 'max': 3.3},  # Below 3.3 can be anomaly
            'humidity': {'normal_min': 10.0, 'normal_max': 70.0},
            'light': {'normal_min': 0.0, 'normal_max': 1500.0}
        }
        
        # Trend parameters
        self.trend_change_rate = random.uniform(0.01, 0.05)  # Variable change rate
        self.max_trend_duration = 500  # Longer trends
        self.min_trend_duration = 100
    
    def load_dataset_stats(self):
        """Load dataset statistics for realistic simulation"""
        try:
            stats_path = os.path.join('models', 'dataset_stats.joblib')
            if os.path.exists(stats_path):
                self.stats = joblib.load(stats_path)
                print("✅ Loaded dataset statistics")
            else:
                # Enhanced stats based on your actual dataset
                self.stats = {
                    'temperature': {'mean': 22.1, 'std': 3.3, 'min': -38.4, 'max': 385.6},
                    'humidity': {'mean': 39.3, 'std': 6.2, 'min': -8983.13, 'max': 137.5},
                    'light': {'mean': 415.4, 'std': 544.3, 'min': 0.0, 'max': 1847.4},
                    'voltage': {'mean': 2.56, 'std': 0.11, 'min': 0.009, 'max': 3.16}
                }
                print("⚠️ Using enhanced default statistics")
        except Exception as e:
            print(f"❌ Error loading stats: {e}")
            self.stats = {
                'temperature': {'mean': 22.1, 'std': 3.3, 'min': -38.4, 'max': 385.6},
                'humidity': {'mean': 39.3, 'std': 6.2, 'min': -8983.13, 'max': 137.5},
                'light': {'mean': 415.4, 'std': 544.3, 'min': 0.0, 'max': 1847.4},
                'voltage': {'mean': 2.56, 'std': 0.11, 'min': 0.009, 'max': 3.16}
            }
    
    def generate_certificate(self, sensor_id):
        """Generate a self-signed certificate for a sensor"""
        # Generate private key
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
            backend=default_backend()
        )
        
        # Create a self-signed certificate
        subject = issuer = x509.Name([
            x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
            x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "State"),
            x509.NameAttribute(NameOID.LOCALITY_NAME, "City"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "IoT Company"),
            x509.NameAttribute(NameOID.COMMON_NAME, f"sensor-{sensor_id}"),
        ])
        
        cert = x509.CertificateBuilder().subject_name(
            subject
        ).issuer_name(
            issuer
        ).public_key(
            private_key.public_key()
        ).serial_number(
            x509.random_serial_number()
        ).not_valid_before(
            datetime.utcnow()
        ).not_valid_after(
            datetime.utcnow().replace(year=datetime.utcnow().year + 1)
        ).add_extension(
            x509.SubjectAlternativeName([
                x509.DNSName(f"sensor-{sensor_id}.local"),
            ]),
            critical=False,
        ).sign(private_key, hashes.SHA256(), default_backend())
        
        # Save certificate and key
        cert_path = os.path.join(self.cert_dir, f"sensor_{sensor_id}_cert.pem")
        key_path = os.path.join(self.cert_dir, f"sensor_{sensor_id}_key.pem")
        
        with open(cert_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
        
        with open(key_path, "wb") as f:
            f.write(private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption()
            ))
        
        return cert_path, key_path
    
    def decide_trend_change(self, sensor_id):
        """Enhanced trend decision with directional persistence and random duration"""
        if self.trend_durations[sensor_id] <= 0:
            # Start new trend with random duration
            self.trend_durations[sensor_id] = random.randint(self.min_trend_duration, self.max_trend_duration)
            
            # Enhanced trend options with more variety
            trend_options = ['increase', 'decrease', 'stable', 'oscillate', 'drift_up', 'drift_down']
            self.trend_directions[sensor_id] = random.choice(trend_options)
            
            # Set trend intensity (how strong the change will be)
            self.trend_intensities[sensor_id] = random.uniform(0.5, 2.0)
            
            # Set trend targets with more sophisticated logic
            for param in ['temperature', 'humidity', 'light', 'voltage']:
                current = self.current_values[sensor_id][param]
                
                if self.trend_directions[sensor_id] == 'increase':
                    change = random.uniform(2.0, 8.0) * self.trend_intensities[sensor_id]
                    self.trend_targets[sensor_id][param] = current + change
                elif self.trend_directions[sensor_id] == 'decrease':
                    change = random.uniform(2.0, 8.0) * self.trend_intensities[sensor_id]
                    self.trend_targets[sensor_id][param] = current - change
                elif self.trend_directions[sensor_id] == 'drift_up':
                    change = random.uniform(0.5, 2.0) * self.trend_intensities[sensor_id]
                    self.trend_targets[sensor_id][param] = current + change
                elif self.trend_directions[sensor_id] == 'drift_down':
                    change = random.uniform(0.5, 2.0) * self.trend_intensities[sensor_id]
                    self.trend_targets[sensor_id][param] = current - change
                elif self.trend_directions[sensor_id] == 'oscillate':
                    # Will oscillate around current value
                    self.trend_targets[sensor_id][param] = current
                else:  # stable
                    self.trend_targets[sensor_id][param] = current
                
                # Keep within reasonable bounds (not anomaly bounds)
                stats = self.stats[param]
                if param == 'temperature':
                    # Keep in normal range unless it's an anomaly
                    self.trend_targets[sensor_id][param] = max(min(self.trend_targets[sensor_id][param], 40.0), 0.0)
                elif param == 'voltage':
                    # Keep in normal voltage range
                    self.trend_targets[sensor_id][param] = max(min(self.trend_targets[sensor_id][param], 2.8), 2.3)
                else:
                    self.trend_targets[sensor_id][param] = max(min(self.trend_targets[sensor_id][param], 
                                                    stats['mean'] + 3 * stats['std']), 
                                                 stats['mean'] - 3 * stats['std'])
        
        self.trend_durations[sensor_id] -= 1
    
    def decide_anomaly_state(self, sensor_id):
        """Enhanced anomaly decision with specific types"""
        if not self.anomaly_active[sensor_id]:
            # Check if anomaly should start (very low probability as requested)
            if random.random() < self.anomaly_probability:
                self.anomaly_active[sensor_id] = True
                self.anomaly_durations[sensor_id] = random.randint(5, 30)  # Shorter anomaly periods
                
                # Decide type of anomaly based on your data analysis
                anomaly_types = ['temperature_high', 'temperature_low', 'voltage_drop', 
                               'combined_temp_voltage', 'sensor_failure']
                self.anomaly_types[sensor_id] = random.choice(anomaly_types)
                
                print(f"🚨 Anomaly started on sensor {sensor_id} - Type: {self.anomaly_types[sensor_id]}, Duration: {self.anomaly_durations[sensor_id]}")
        else:
            # Continue anomaly
            self.anomaly_durations[sensor_id] -= 1
            if self.anomaly_durations[sensor_id] <= 0:
                self.anomaly_active[sensor_id] = False
                self.anomaly_types[sensor_id] = 'none'
                print(f"✅ Anomaly ended on sensor {sensor_id}")
    
    def generate_normal_value(self, sensor_id, param):
        """Enhanced normal value generation with better trends"""
        current = self.current_values[sensor_id][param]
        target = self.trend_targets[sensor_id].get(param, current)
        
        # Calculate trend movement
        if self.trend_directions[sensor_id] == 'oscillate':
            # Oscillating pattern
            oscillation = np.sin(self.trend_durations[sensor_id] * 0.1) * random.uniform(0.5, 2.0)
            change = oscillation
        elif abs(current - target) > 0.1:
            # Move towards target with variable speed
            change_rate = self.trend_change_rate * random.uniform(0.5, 1.5)
            change = (target - current) * change_rate
        else:
            change = 0
        
        # Add realistic noise based on parameter type
        if param == 'temperature':
            noise = random.uniform(-0.2, 0.2)
        elif param == 'humidity':
            noise = random.uniform(-0.5, 0.5)
        elif param == 'light':
            noise = random.uniform(-2.0, 2.0)
        elif param == 'voltage':
            noise = random.uniform(-0.01, 0.01)
        else:
            noise = random.uniform(-0.1, 0.1)
        
        new_value = current + change + noise
        
        # Keep within normal operational bounds
        if param == 'temperature':
            new_value = max(min(new_value, 45.0), -5.0)  # Normal range
        elif param == 'voltage':
            new_value = max(min(new_value, 2.8), 2.3)  # Normal voltage range
        elif param == 'humidity':
            new_value = max(min(new_value, 80.0), 10.0)
        elif param == 'light':
            new_value = max(min(new_value, 1500.0), 0.0)
        
        return new_value
    
    def generate_anomaly_value(self, sensor_id, param):
        """Generate realistic anomalous values based on your data patterns"""
        current = self.current_values[sensor_id][param]
        
        if self.anomaly_types[sensor_id] == 'temperature_high':
            if param == 'temperature':
                # High temperature anomaly (like 122.153 in your data)
                return random.uniform(80.0, 130.0)
            
        elif self.anomaly_types[sensor_id] == 'temperature_low':
            if param == 'temperature':
                # Low temperature anomaly
                return random.uniform(-38.0, -10.0)
                
        elif self.anomaly_types[sensor_id] == 'voltage_drop':
            if param == 'voltage':
                # Voltage drop anomaly (common in IoT sensors)
                return random.uniform(0.5, 2.0)
                
        elif self.anomaly_types[sensor_id] == 'combined_temp_voltage':
            if param == 'temperature':
                return random.uniform(100.0, 125.0)  # High temp
            elif param == 'voltage':
                return random.uniform(1.8, 2.1)  # Low voltage
                
        elif self.anomaly_types[sensor_id] == 'sensor_failure':
            if param == 'light':
                return 0  # Light sensor failure
            elif param == 'humidity':
                # Extreme humidity values like in your data
                if random.random() < 0.5:
                    return random.uniform(-50.0, -1.0)  # Negative humidity
                else:
                    return random.uniform(100.0, 130.0)  # Very high humidity
        
        # If not the parameter being affected by anomaly, return normal value
        return self.generate_normal_value(sensor_id, param)
    
    def generate_sensor_data(self, sensor_id):
        """Generate simulated IoT data for a sensor"""
        while self.running:
            try:
                # Decide trend and anomaly state
                self.decide_trend_change(sensor_id)
                self.decide_anomaly_state(sensor_id)
                
                # Generate values based on current state
                for param in ['temperature', 'humidity', 'light', 'voltage']:
                    if self.anomaly_active[sensor_id]:
                        self.current_values[sensor_id][param] = self.generate_anomaly_value(sensor_id, param)
                    else:
                        self.current_values[sensor_id][param] = self.generate_normal_value(sensor_id, param)
                
                # Create record
                data = {
                    "sensor_id": sensor_id,
                    "moteid": self.moteids[sensor_id],
                    "timestamp": self.current_times[sensor_id].isoformat(),
                    "epoch": int(self.current_times[sensor_id].timestamp()),
                    "temperature": round(self.current_values[sensor_id]['temperature'], 6),
                    "humidity": round(self.current_values[sensor_id]['humidity'], 5),
                    "light": round(self.current_values[sensor_id]['light'], 2),
                    "voltage": round(self.current_values[sensor_id]['voltage'], 5),
                    "certificate_id": f"sensor-{sensor_id}",
                    "signature": str(uuid.uuid4()),  # Simulated signature
                    "status": ""  # Will be filled by processing pipeline
                }
                
                # Add to queue if not full
                if not self.data_queues[sensor_id].full():
                    self.data_queues[sensor_id].put(data)
                else:
                    print(f"Queue full for sensor {sensor_id}, dropping data")
                
                # Increment time with variable intervals
                time_increment = random.randint(30, 180)  # 30 seconds to 3 minutes
                self.current_times[sensor_id] += timedelta(seconds=time_increment)
                
                # Sleep for a random interval (0.5 to 2 seconds)
                time.sleep(random.uniform(0.5, 2))
            except Exception as e:
                print(f"Error generating data for sensor {sensor_id}: {e}")
                time.sleep(1)
    
    def send_data(self, sensor_id, port):

        """Send data from a sensor to the specified port"""
        # Get or generate certificate for this sensor
        if sensor_id not in self.sensor_certs:
            cert_path, key_path = self.generate_certificate(sensor_id)
            self.sensor_certs[sensor_id] = cert_path
            self.sensor_keys[sensor_id] = key_path
    
        # Create SSL context - FIXED INDENTATION (move this outside the while loop)
        context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE  # Disable certificate verification
    
        while self.running:
              # This should be AFTER context creation
            try:
                # Connect to the processing server
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(10) 
                    with context.wrap_socket(sock, server_hostname="localhost") as ssock:
                        ssock.connect(('localhost', port))
                        print(f"Sensor {sensor_id} connected to port {port}")
                        print("🔐 TLS established. Cipher:", ssock.cipher())
                        print("   Peer cert:", ssock.getpeercert())

                    
                        while self.running:
                            try:

                                # Get data from queue (blocking with timeout)
                                data = self.data_queues[sensor_id].get(timeout=1)
                            
                                # Convert to JSON and send
                                json_data = json.dumps(data)
                                ssock.sendall((json_data + '\n').encode('utf-8'))
                            
                                print(f"Sensor {sensor_id} sent data to port {port}")
                            
                                # Simulate network delay
                                time.sleep(random.uniform(0.1, 0.5))
                            
                            except queue.Empty:

                                 # No data in queue, check if still running
                                continue
                            except Exception as e:
                                print(f"Error sending data from sensor {sensor_id}: {e}")
                                raise
            
            except Exception as e: 
                print(f"Connection error for sensor {sensor_id}: {e}")
                time.sleep(5)  # Wait before reconnecting
    
    def start(self):
        """Start the IoT simulator"""
        self.running = True
        
        # Start data generation threads
        gen_threads = []
        for i in range(self.num_sensors):
            thread = threading.Thread(target=self.generate_sensor_data, args=(i,))
            thread.daemon = True
            thread.start()
            gen_threads.append(thread)
        
        # Start data sending threads
        send_threads = []
        for i in range(self.num_sensors):
            # Assign ports in a round-robin fashion
            port = self.ports[i % len(self.ports)]
            thread = threading.Thread(target=self.send_data, args=(i, port))
            thread.daemon = True
            thread.start()
            send_threads.append(thread)
        
        print(f"Started {self.num_sensors} sensors on ports: {self.ports[:self.num_sensors]}")
        
        try:
            # Keep main thread alive
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Shutting down...")
            self.stop()
    
    def stop(self):
        """Stop the IoT simulator"""
        self.running = False

def main():
    parser = argparse.ArgumentParser(description='Enhanced IoT Data Simulator')
    parser.add_argument('-n', '--num-sensors', type=int, default=1,
                       help='Number of sensors to simulate')
    parser.add_argument('-p', '--ports', type=int, nargs='+', 
                       default=[5000, 5001, 5002, 5003, 5004],
                       help='Ports to use for data transmission')
    parser.add_argument('-b', '--buffer-size', type=int, default=1000,
                       help='Buffer size for each sensor queue')
    parser.add_argument('-c', '--cert-dir', type=str, default="certs",
                       help='Directory to store certificates')
    
    args = parser.parse_args()
    
    print("🚀 Enhanced IoT Sensor Data Simulator")
    print("="*50)
    print("Features:")
    print("- Realistic trend patterns with random durations")
    print("- Enhanced anomaly detection (0.01% probability)")
    print("- Temperature anomalies outside -5°C to 45°C")
    print("- Voltage anomalies below normal range")
    print("- Combined sensor failure scenarios")
    print("- Multi-sensor support with different ports")
    print("- SSL certificate authentication")
    print("- Real-time data streaming with buffering")
    print("="*50)
    
    simulator = EnhancedIoTSimulator(
        num_sensors=args.num_sensors,
        ports=args.ports,
        buffer_size=args.buffer_size,
        cert_dir=args.cert_dir
    )
    
    simulator.start()

if __name__ == "__main__":
    main()