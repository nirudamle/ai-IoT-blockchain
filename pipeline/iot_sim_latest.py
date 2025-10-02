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

class HybridIoTSimulator:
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
        
        # YOUR SIMULATOR LOGIC - Per sensor state
        self.sensor_states = {}
        
        # Initialize each sensor's state with YOUR logic
        for sensor_id in range(num_sensors):
            self.initialize_sensor_state(sensor_id)
    
    def initialize_sensor_state(self, sensor_id):
        """Initialize YOUR simulation state for a sensor"""
        state = {}
        
        # Start from current system date
        state['current_time'] = datetime.now()
        state['moteid'] = sensor_id + 1
        state['epoch_counter'] = 0  # Start from 0 as requested
        
        # VOLTAGE THRESHOLD - Primary decision maker
        state['VOLTAGE_THRESHOLD'] = 2.33  # Below this = anomaly, above = normal
        
        # ANOMALY PHASE CONTROL SYSTEM
        state['anomaly_phase_active'] = False
        state['anomaly_phase_duration'] = 0
        state['anomaly_phase_elapsed'] = 0
        state['anomaly_behavior_type'] = 'none'
        state['anomaly_phase_probability'] = 0.001  # 0.1% chance
        
        # RECOVERY CONTROL SYSTEM
        state['recovery_phase_active'] = False
        state['recovery_phase_duration'] = 0
        state['recovery_phase_elapsed'] = 0
        state['recovery_start_voltage'] = None
        
        # TEMPERATURE RECOVERY SYSTEM
        state['last_normal_temperature'] = random.uniform(18.0, 28.0)
        state['anomaly_start_time'] = None
        state['temperature_before_anomaly'] = None
        
        # Enhanced trend control variables
        state['trend_duration'] = 0
        state['trend_direction'] = 'stable'
        state['trend_target'] = {}
        state['trend_intensity'] = 1.0
        
        # Current sensor values
        state['current_values'] = {
            'temperature': state['last_normal_temperature'],
            'humidity': random.uniform(30.0, 50.0),
            'light': random.uniform(50.0, 300.0),
            'voltage': random.uniform(2.4, 2.7)
        }
        
        # Trend parameters
        state['trend_change_rate'] = random.uniform(0.01, 0.05)
        state['max_trend_duration'] = 500
        state['min_trend_duration'] = 100
        
        # Real-world correlation factors
        state['temp_humidity_correlation'] = -0.3
        
        # Anomaly behavior patterns
        state['anomaly_oscillation_phase'] = 0
        state['anomaly_trend_direction'] = 1
        
        self.sensor_states[sensor_id] = state
    
    def load_dataset_stats(self):
        """Load dataset statistics for realistic simulation"""
        try:
            stats_path = os.path.join('models', 'dataset_stats.joblib')
            if os.path.exists(stats_path):
                self.stats = joblib.load(stats_path)
                print("✅ Loaded dataset statistics")
            else:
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

    # YOUR CORE SIMULATOR LOGIC METHODS
    def decide_phase_transitions(self, sensor_id):
        """YOUR LOGIC: Decide phase transitions"""
        state = self.sensor_states[sensor_id]
        
        if not state['anomaly_phase_active'] and not state['recovery_phase_active']:
            # NORMAL PHASE: Check if anomaly phase should start
            if random.random() < state['anomaly_phase_probability']:
                self.start_anomaly_phase(sensor_id)
                
        elif state['anomaly_phase_active'] and not state['recovery_phase_active']:
            # ANOMALY PHASE: Continue or transition to recovery
            state['anomaly_phase_elapsed'] += 1
            if state['anomaly_phase_elapsed'] >= state['anomaly_phase_duration']:
                self.start_recovery_phase(sensor_id)
                
        elif state['recovery_phase_active']:
            # RECOVERY PHASE: Continue or end recovery
            state['recovery_phase_elapsed'] += 1
            if state['recovery_phase_elapsed'] >= state['recovery_phase_duration']:
                self.end_recovery_phase(sensor_id)

    def start_anomaly_phase(self, sensor_id):
        """YOUR LOGIC: Start an anomaly phase"""
        state = self.sensor_states[sensor_id]
        
        state['anomaly_phase_active'] = True
        state['anomaly_phase_elapsed'] = 0
        state['anomaly_start_time'] = state['current_time']
        state['temperature_before_anomaly'] = state['current_values']['temperature']
        
        # Random duration
        duration_type = random.choices(
            ['short', 'medium', 'long', 'very_long'],
            weights=[70, 20, 8, 2],
            k=1
        )[0]
        
        if duration_type == 'short':
            state['anomaly_phase_duration'] = random.randint(4, 20)
        elif duration_type == 'medium':
            state['anomaly_phase_duration'] = random.randint(10, 60)
        elif duration_type == 'long':
            state['anomaly_phase_duration'] = random.randint(60, 240)
        else:
            state['anomaly_phase_duration'] = random.randint(240, 960)
        
        # Choose anomaly behavior type
        behavior_types = [
            'sudden_rise', 'sudden_fall', 'oscillation', 'unpredictable',
            'stuck_high', 'stuck_low', 'gradual_drift'
        ]
        
        state['anomaly_behavior_type'] = random.choice(behavior_types)
        
        # Initialize behavior-specific parameters
        if state['anomaly_behavior_type'] == 'oscillation':
            state['anomaly_oscillation_phase'] = 0
        elif state['anomaly_behavior_type'] in ['sudden_rise', 'gradual_drift']:
            state['anomaly_trend_direction'] = 1
        elif state['anomaly_behavior_type'] in ['sudden_fall']:
            state['anomaly_trend_direction'] = -1
        
        print(f"🚨 ANOMALY PHASE STARTED on sensor {sensor_id}: {state['anomaly_behavior_type']} for {state['anomaly_phase_duration']} records")

    def start_recovery_phase(self, sensor_id):
        """YOUR LOGIC: Start recovery phase"""
        state = self.sensor_states[sensor_id]
        
        state['anomaly_phase_active'] = False
        state['recovery_phase_active'] = True
        state['recovery_phase_elapsed'] = 0
        state['recovery_start_voltage'] = state['current_values']['voltage']
        
        # Recovery duration based on anomaly duration
        anomaly_duration_minutes = (state['current_time'] - state['anomaly_start_time']).total_seconds() / 60
        
        if anomaly_duration_minutes < 10:
            state['recovery_phase_duration'] = random.randint(3, 8)
        elif anomaly_duration_minutes < 60:
            state['recovery_phase_duration'] = random.randint(5, 15)
        else:
            state['recovery_phase_duration'] = random.randint(10, 25)
        
        # Calculate recovery temperature target
        self.calculate_recovery_temperature(sensor_id, anomaly_duration_minutes)
        
        print(f"🔄 RECOVERY PHASE STARTED on sensor {sensor_id}: {state['recovery_phase_duration']} records")

    def end_recovery_phase(self, sensor_id):
        """YOUR LOGIC: End recovery phase"""
        state = self.sensor_states[sensor_id]
        state['recovery_phase_active'] = False
        state['anomaly_start_time'] = None
        print(f"✅ RECOVERY PHASE COMPLETED on sensor {sensor_id}")

    def calculate_recovery_temperature(self, sensor_id, anomaly_duration_minutes):
        """YOUR LOGIC: Calculate recovery temperature"""
        state = self.sensor_states[sensor_id]
        base_temp = state['temperature_before_anomaly']
        time_factor = anomaly_duration_minutes / 60.0
        
        natural_change = random.uniform(-0.5, 0.5) * time_factor
        
        if anomaly_duration_minutes < 10:
            deviation = random.uniform(-1.0, 1.0)
        elif anomaly_duration_minutes < 60:
            deviation = random.uniform(-2.0, 2.0)
        else:
            deviation = random.uniform(-4.0, 4.0)
        
        state['last_normal_temperature'] = base_temp + natural_change + deviation
        state['last_normal_temperature'] = max(min(state['last_normal_temperature'], 35.0), 10.0)

    def generate_voltage(self, sensor_id):
        """YOUR LOGIC: Generate voltage based on phase"""
        state = self.sensor_states[sensor_id]
        
        if state['anomaly_phase_active']:
            return random.uniform(0.5, 2.329)
            
        elif state['recovery_phase_active']:
            recovery_progress = state['recovery_phase_elapsed'] / state['recovery_phase_duration']
            min_voltage = state['recovery_start_voltage'] if state['recovery_start_voltage'] else 1.5
            min_voltage = min(min_voltage, 2.2)
            target_voltage = random.uniform(2.35, 2.7)
            
            if recovery_progress < 0.8:
                max_allowed = min(2.329, min_voltage + (2.329 - min_voltage) * recovery_progress / 0.8)
                voltage = random.uniform(min_voltage, max_allowed)
            else:
                current_min = 2.3
                progress_in_final_phase = (recovery_progress - 0.8) / 0.2
                current_max = 2.3 + (target_voltage - 2.3) * progress_in_final_phase
                voltage = random.uniform(current_min, current_max)
                
            return voltage
            
        else:
            return random.uniform(2.33, 2.8)

    def generate_anomaly_temperature(self, sensor_id):
        """YOUR LOGIC: Generate anomaly temperature"""
        state = self.sensor_states[sensor_id]
        current_temp = state['current_values']['temperature']
        
        if state['anomaly_behavior_type'] == 'sudden_rise':
            if state['anomaly_phase_elapsed'] < 3:
                change = random.uniform(10.0, 30.0)
            else:
                change = random.uniform(-2.0, 15.0)
            new_temp = current_temp + change
            new_temp = max(min(new_temp, 150.0), current_temp)
            
        elif state['anomaly_behavior_type'] == 'sudden_fall':
            if state['anomaly_phase_elapsed'] < 3:
                change = random.uniform(-30.0, -10.0)
            else:
                change = random.uniform(-15.0, 2.0)
            new_temp = current_temp + change
            new_temp = max(min(new_temp, current_temp), -20.0)
            
        elif state['anomaly_behavior_type'] == 'oscillation':
            state['anomaly_oscillation_phase'] += random.uniform(0.2, 0.8)
            amplitude = random.uniform(15.0, 40.0)
            center = state['temperature_before_anomaly'] + random.uniform(-10, 10)
            new_temp = center + amplitude * np.sin(state['anomaly_oscillation_phase'])
            
        elif state['anomaly_behavior_type'] == 'unpredictable':
            if random.random() < 0.3:
                new_temp = random.uniform(-15.0, 120.0)
            else:
                change = random.uniform(-20.0, 25.0)
                new_temp = current_temp + change
                new_temp = max(min(new_temp, 100.0), -10.0)
                
        elif state['anomaly_behavior_type'] == 'stuck_high':
            if state['anomaly_phase_elapsed'] < 2:
                new_temp = random.uniform(80.0, 120.0)
            else:
                new_temp = current_temp + random.uniform(-3.0, 3.0)
                new_temp = max(new_temp, 75.0)
                
        elif state['anomaly_behavior_type'] == 'stuck_low':
            if state['anomaly_phase_elapsed'] < 2:
                new_temp = random.uniform(-15.0, 5.0)
            else:
                new_temp = current_temp + random.uniform(-3.0, 3.0)
                new_temp = min(new_temp, 8.0)
                
        elif state['anomaly_behavior_type'] == 'gradual_drift':
            drift_rate = random.uniform(2.0, 8.0)
            if state['anomaly_trend_direction'] > 0:
                new_temp = current_temp + drift_rate
                if new_temp > 100.0:
                    state['anomaly_trend_direction'] = -1
            else:
                new_temp = current_temp - drift_rate
                if new_temp < -10.0:
                    state['anomaly_trend_direction'] = 1
                    
        else:
            new_temp = current_temp + random.uniform(-5.0, 5.0)
        
        return new_temp

    def generate_recovery_temperature(self, sensor_id):
        """YOUR LOGIC: Generate recovery temperature"""
        state = self.sensor_states[sensor_id]
        current_temp = state['current_values']['temperature']
        target_temp = state['last_normal_temperature']
        
        recovery_progress = state['recovery_phase_elapsed'] / state['recovery_phase_duration']
        temp_difference = target_temp - current_temp
        movement = temp_difference * random.uniform(0.1, 0.3) * (1 + recovery_progress)
        
        recovery_temp = current_temp + movement
        recovery_temp += random.uniform(-0.5, 0.5)
        
        return recovery_temp

    def update_trend_for_normal_data(self, sensor_id):
        """YOUR LOGIC: Update trend parameters"""
        state = self.sensor_states[sensor_id]
        
        if state['trend_duration'] <= 0:
            state['trend_duration'] = random.randint(state['min_trend_duration'], state['max_trend_duration'])
            
            trend_options = ['warming', 'cooling', 'stable', 'morning_rise', 'evening_drop', 'gentle_drift']
            state['trend_direction'] = random.choice(trend_options)
            state['trend_intensity'] = random.uniform(0.3, 1.0)
            
            current_temp = state['current_values']['temperature']
            current_humidity = state['current_values']['humidity']
            
            if state['trend_direction'] == 'warming':
                temp_change = random.uniform(2.0, 5.0)
                state['trend_target']['temperature'] = min(current_temp + temp_change, 35.0)
                humidity_change = random.uniform(-3.0, -1.0)
                state['trend_target']['humidity'] = max(current_humidity + humidity_change, 20.0)
                
            elif state['trend_direction'] == 'cooling':
                temp_change = random.uniform(-5.0, -2.0)
                state['trend_target']['temperature'] = max(current_temp + temp_change, 10.0)
                humidity_change = random.uniform(1.0, 4.0)
                state['trend_target']['humidity'] = min(current_humidity + humidity_change, 70.0)
                
            elif state['trend_direction'] == 'morning_rise':
                temp_change = random.uniform(3.0, 7.0)
                state['trend_target']['temperature'] = min(current_temp + temp_change, 30.0)
                humidity_change = random.uniform(-2.0, 1.0)
                state['trend_target']['humidity'] = max(min(current_humidity + humidity_change, 65.0), 25.0)
                
            elif state['trend_direction'] == 'evening_drop':
                temp_change = random.uniform(-4.0, -1.0)
                state['trend_target']['temperature'] = max(current_temp + temp_change, 15.0)
                humidity_change = random.uniform(0.5, 3.0)
                state['trend_target']['humidity'] = min(current_humidity + humidity_change, 65.0)
                
            elif state['trend_direction'] == 'gentle_drift':
                temp_change = random.uniform(-1.5, 1.5)
                humidity_change = random.uniform(-2.0, 2.0)
                state['trend_target']['temperature'] = max(min(current_temp + temp_change, 32.0), 12.0)
                state['trend_target']['humidity'] = max(min(current_humidity + humidity_change, 65.0), 25.0)
                
            else:
                state['trend_target']['temperature'] = current_temp
                state['trend_target']['humidity'] = current_humidity
        
        state['trend_duration'] -= 1

    def generate_normal_temperature(self, sensor_id):
        """YOUR LOGIC: Generate normal temperature"""
        state = self.sensor_states[sensor_id]
        current = state['current_values']['temperature']
        target = state['trend_target'].get('temperature', current)
        
        if abs(current - target) > 0.1:
            change_rate = state['trend_change_rate'] * random.uniform(0.5, 1.2)
            change = (target - current) * change_rate
        else:
            change = 0
        
        noise = random.uniform(-0.15, 0.15)
        new_value = current + change + noise
        new_value = max(min(new_value, 40.0), 5.0)
        
        state['last_normal_temperature'] = new_value
        return new_value

    def generate_humidity_correlated(self, sensor_id, temperature):
        """YOUR LOGIC: Generate correlated humidity"""
        state = self.sensor_states[sensor_id]
        current = state['current_values']['humidity']
        
        temp_change = temperature - state['current_values']['temperature']
        correlation_effect = temp_change * state['temp_humidity_correlation'] * random.uniform(0.5, 2.0)
        
        if not state['anomaly_phase_active'] and not state['recovery_phase_active']:
            target = state['trend_target'].get('humidity', current)
            if abs(current - target) > 0.2:
                change_rate = state['trend_change_rate'] * random.uniform(0.3, 0.8)
                change = (target - current) * change_rate
            else:
                change = 0
        else:
            if state['anomaly_phase_active'] and state['anomaly_behavior_type'] == 'unpredictable':
                if random.random() < 0.2:
                    return random.uniform(-30.0, 120.0)
            change = random.uniform(-2.0, 2.0)
        
        noise = random.uniform(-0.5, 0.5)
        new_value = current + change + correlation_effect + noise
        
        if state['anomaly_phase_active']:
            new_value = max(min(new_value, 150.0), -50.0)
        else:
            new_value = max(min(new_value, 75.0), 15.0)
        
        return new_value

    def generate_light_random(self, sensor_id):
        """YOUR LOGIC: Generate light data"""
        state = self.sensor_states[sensor_id]
        current = state['current_values']['light']
        
        if random.random() < 0.15:
            change = random.uniform(-100, 200)
        else:
            change = random.uniform(-20, 30)
        
        noise = random.uniform(-10, 15)
        new_value = current + change + noise
        new_value = max(min(new_value, 1500.0), 0.0)
        
        return new_value

    def get_current_phase(self, sensor_id):
        """YOUR LOGIC: Get current phase"""
        state = self.sensor_states[sensor_id]
        if state['anomaly_phase_active']:
            return 'anomaly'
        elif state['recovery_phase_active']:
            return 'recovery'
        else:
            return 'normal'

    def generate_single_record(self, sensor_id):
        """YOUR LOGIC: Generate single record (adapted for real-time)"""
        state = self.sensor_states[sensor_id]
        
        # STEP 1: Decide phase transitions
        self.decide_phase_transitions(sensor_id)
        
        # STEP 2: Generate voltage with STRICT control
        state['current_values']['voltage'] = self.generate_voltage(sensor_id)
        
        # STEP 3: Generate temperature based on phase
        if state['anomaly_phase_active']:
            state['current_values']['temperature'] = self.generate_anomaly_temperature(sensor_id)
        elif state['recovery_phase_active']:
            state['current_values']['temperature'] = self.generate_recovery_temperature(sensor_id)
        else:
            self.update_trend_for_normal_data(sensor_id)
            state['current_values']['temperature'] = self.generate_normal_temperature(sensor_id)
        
        # STEP 4: Generate other sensors
        state['current_values']['humidity'] = self.generate_humidity_correlated(sensor_id, state['current_values']['temperature'])
        state['current_values']['light'] = self.generate_light_random(sensor_id)
        
        # STEP 5: Increment counters
        state['epoch_counter'] += 1
        
        # Create record (using FRIEND'S format for compatibility)
        record = {
            "sensor_id": sensor_id,
            "moteid": state['moteid'],
            "timestamp": state['current_time'].isoformat(),
            "epoch": state['epoch_counter'],
            "temperature": round(state['current_values']['temperature'], 6),
            "humidity": round(state['current_values']['humidity'], 5),
            "light": round(state['current_values']['light'], 2),
            "voltage": round(state['current_values']['voltage'], 5),
            "certificate_id": f"sensor-{sensor_id}",
            "signature": str(uuid.uuid4()),
            "status": self.get_current_phase(sensor_id).upper()  # Add phase info
        }
        
        # STEP 6: Increment time
        time_increment = random.randint(30, 120)
        state['current_time'] += timedelta(seconds=time_increment)
        
        return record

    # FRIEND'S SECURITY AND INFRASTRUCTURE METHODS (KEPT AS IS)
    def generate_certificate(self, sensor_id):
        """FRIEND'S LOGIC: Generate certificate (KEEP AS IS)"""
        private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
            backend=default_backend()
        )
        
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

    def generate_sensor_data(self, sensor_id):
        """COMBINED LOGIC: Generate data using YOUR logic in real-time"""
        while self.running:
            try:
                # Use YOUR data generation logic
                data = self.generate_single_record(sensor_id)
                
                # Add to queue if not full
                if not self.data_queues[sensor_id].full():
                    self.data_queues[sensor_id].put(data)
                else:
                    print(f"Queue full for sensor {sensor_id}, dropping data")
                
                # Sleep for realistic interval (0.5 to 2 seconds)
                time.sleep(random.uniform(0.5, 2))
                
            except Exception as e:
                print(f"Error generating data for sensor {sensor_id}: {e}")
                time.sleep(1)

    def send_data(self, sensor_id, port):
        """FRIEND'S LOGIC: Send data with security (KEEP AS IS)"""
        if sensor_id not in self.sensor_certs:
            cert_path, key_path = self.generate_certificate(sensor_id)
            self.sensor_certs[sensor_id] = cert_path
            self.sensor_keys[sensor_id] = key_path
    
        context = ssl.create_default_context(ssl.Purpose.SERVER_AUTH)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    
        while self.running:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(10) 
                    with context.wrap_socket(sock, server_hostname="localhost") as ssock:
                        ssock.connect(('localhost', port))
                        print(f"Sensor {sensor_id} connected to port {port}")
                        print("🔐 TLS established. Cipher:", ssock.cipher())
                    
                        while self.running:
                            try:
                                data = self.data_queues[sensor_id].get(timeout=1)
                                json_data = json.dumps(data)
                                ssock.sendall((json_data + '\n').encode('utf-8'))
                                print(f"Sensor {sensor_id} sent data to port {port}")
                                time.sleep(random.uniform(0.1, 0.5))
                            
                            except queue.Empty:
                                continue
                            except Exception as e:
                                print(f"Error sending data from sensor {sensor_id}: {e}")
                                raise
            
            except Exception as e: 
                print(f"Connection error for sensor {sensor_id}: {e}")
                time.sleep(5)

    def start(self):
        """FRIEND'S LOGIC: Start the simulator (KEEP AS IS)"""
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
            port = self.ports[i % len(self.ports)]
            thread = threading.Thread(target=self.send_data, args=(i, port))
            thread.daemon = True
            thread.start()
            send_threads.append(thread)
        
        print(f"🚀 HYBRID IoT Simulator Started")
        print(f"📡 {self.num_sensors} sensors on ports: {self.ports[:self.num_sensors]}")
        print("🔋 Features: YOUR Data Logic + FRIEND'S Security Pipeline")
        print("🌡️  Realistic Berkeley patterns with 3-phase anomaly system")
        
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            print("Shutting down...")
            self.stop()
    
    def stop(self):
        """FRIEND'S LOGIC: Stop the simulator (KEEP AS IS)"""
        self.running = False

def main():
    parser = argparse.ArgumentParser(description='Hybrid IoT Data Simulator')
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
    
    print("🚀 HYBRID IoT Sensor Data Simulator - BEST OF BOTH WORLDS")
    print("="*60)
    print("YOUR Contributions:")
    print("- 🌡️  Realistic Berkeley Lab temperature patterns")
    print("- 🔋 STRICT voltage threshold enforcement (2.33V)")
    print("- 🔄 3-PHASE SYSTEM: Normal → Anomaly → Recovery")
    print("- ⚡ Smart anomaly behaviors (rise, fall, oscillation, etc.)")
    print("- 💧 Temperature-correlated humidity")
    print("")
    print("FRIEND'S Contributions:")
    print("- 🔐 SSL/TLS certificate authentication")
    print("- 📡 Multi-sensor real-time streaming")
    print("- 🛡️  Secure data transmission pipeline")
    print("- ⚡ Queue-based buffering system")
    print("- 🔄 Multi-threading architecture")
    print("="*60)
    
    simulator = HybridIoTSimulator(
        num_sensors=args.num_sensors,
        ports=args.ports,
        buffer_size=args.buffer_size,
        cert_dir=args.cert_dir
    )
    
    simulator.start()

if __name__ == "__main__":
    main()