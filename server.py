#!/usr/bin/env python3
"""
CHAT ROOM SERVER - Multi-User Chat System
Demonstrates: Multi-threading, Mutex Locks, Producer-Consumer Pattern
"""

import socket
import threading
import signal
import sys
import time
import logging
from datetime import datetime
from collections import defaultdict
import argparse

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

class ChatServer:
    def __init__(self, host='0.0.0.0', port=5555, max_clients=50):
        self.host = host
        self.port = port
        self.max_clients = max_clients
        self.server_socket = None
        self.running = False
        
        # Shared resources (protected by mutex locks)
        self.clients = {}      # client_id -> {socket, username, room}
        self.rooms = defaultdict(list)  # room_name -> [client_ids]
        self.client_lock = threading.Lock()  # Mutex for clients/rooms
        
        # Message queue (Producer-Consumer pattern)
        self.message_queue = []
        self.queue_lock = threading.Lock()
        
        # Statistics
        self.stats = {
            'total_messages': 0,
            'total_connections': 0,
            'peak_clients': 0,
            'start_time': None
        }
        
        # Create default room
        self.rooms['general'] = []
        logger.info(f"Server initialized on {host}:{port}")
    
    def start(self):
        """Start the server"""
        try:
            # Create socket
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(self.max_clients)
            self.running = True
            self.stats['start_time'] = datetime.now()
            
            # Setup signal handlers
            signal.signal(signal.SIGINT, self.signal_handler)
            signal.signal(signal.SIGTERM, self.signal_handler)
            
            logger.info(f"Server started on {self.host}:{self.port}")
            print("\n" + "="*50)
            print("CHAT ROOM SERVER RUNNING")
            print("="*50)
            print(f"Host: {self.host}")
            print(f"Port: {self.port}")
            print("Press Ctrl+C to shutdown\n")
            
            # Start broadcaster thread (Consumer)
            broadcaster = threading.Thread(target=self.broadcast_messages, daemon=True)
            broadcaster.start()
            logger.info("Broadcaster thread started")
            
            # Accept clients (Main thread)
            while self.running:
                try:
                    client_socket, address = self.server_socket.accept()
                    logger.info(f"New connection from {address}")
                    
                    # Create thread for this client
                    client_thread = threading.Thread(
                        target=self.handle_client,
                        args=(client_socket, address),
                        daemon=True
                    )
                    client_thread.start()
                    
                    # Update stats
                    with self.client_lock:
                        self.stats['total_connections'] += 1
                        current = len(self.clients)
                        if current > self.stats['peak_clients']:
                            self.stats['peak_clients'] = current
                            
                except OSError:
                    if self.running:
                        logger.error("Socket error")
                    break
                    
        except Exception as e:
            logger.error(f"Server error: {e}")
        finally:
            self.shutdown()
    
    def handle_client(self, client_socket, address):
        """Handle individual client connection (runs in its own thread)"""
        client_id = threading.get_ident()
        username = None
        
        try:
            # Get username
            client_socket.send("USERNAME".encode())
            username = client_socket.recv(1024).decode().strip()
            
            if not username:
                client_socket.close()
                return
            
            # Check for duplicate username
            with self.client_lock:
                existing = [c['username'] for c in self.clients.values()]
                if username in existing:
                    client_socket.send("ERROR: Username taken".encode())
                    client_socket.close()
                    return
            
            # Register client
            with self.client_lock:
                self.clients[client_id] = {
                    'socket': client_socket,
                    'username': username,
                    'address': address,
                    'room': 'general',
                    'join_time': datetime.now()
                }
                self.rooms['general'].append(client_id)
            
            # Send welcome message
            welcome = f"\n{'='*50}\n"
            welcome += f"WELCOME {username}!\n"
            welcome += f"{'='*50}\n"
            welcome += f"Users online: {len(self.clients)}\n"
            welcome += f"Room: general\n"
            welcome += f"Type /help for commands\n"
            welcome += f"{'='*50}\n"
            client_socket.send(welcome.encode())
            
            # Announce join
            self.add_message('system', f"{username} joined the chat", 'general')
            self.broadcast_user_list()
            
            logger.info(f"{username} connected from {address}")
            
            # Handle messages from client
            while self.running:
                try:
                    message = client_socket.recv(4096).decode()
                    if not message:
                        break
                    
                    if message.startswith('/'):
                        self.handle_command(client_id, message)
                    else:
                        room = self.clients[client_id]['room']
                        self.add_message(username, message, room)
                        
                except (ConnectionResetError, BrokenPipeError):
                    break
                    
        except Exception as e:
            logger.error(f"Error for {username}: {e}")
        finally:
            self.remove_client(client_id, username)
            client_socket.close()
    
    def add_message(self, sender, message, room):
        """Add message to queue (Producer)"""
        timestamp = datetime.now().strftime('%H:%M:%S')
        
        if sender == 'system':
            formatted = f"\n[{timestamp}] {message}"
        else:
            formatted = f"\n[{timestamp}] <{sender}>: {message}"
        
        with self.queue_lock:
            self.message_queue.append({
                'room': room,
                'message': formatted,
                'sender': sender
            })
    
    def broadcast_messages(self):
        """Send messages to clients (Consumer)"""
        while self.running:
            try:
                time.sleep(0.05)
                
                with self.queue_lock:
                    if not self.message_queue:
                        continue
                    
                    messages = self.message_queue.copy()
                    self.message_queue.clear()
                
                for msg in messages:
                    room = msg['room']
                    message = msg['message']
                    
                    with self.client_lock:
                        for client_id in self.rooms.get(room, []):
                            if client_id in self.clients:
                                try:
                                    self.clients[client_id]['socket'].send(message.encode())
                                    self.stats['total_messages'] += 1
                                except:
                                    pass
                                    
            except Exception as e:
                if self.running:
                    logger.error(f"Broadcaster error: {e}")
    
    def handle_command(self, client_id, command):
        """Process slash commands"""
        if client_id not in self.clients:
            return
        
        client = self.clients[client_id]
        parts = command.split()
        cmd = parts[0].lower()
        
        if cmd == '/help':
            help_text = """
COMMANDS:
/help      - Show this help
/users     - List online users
/rooms     - List available rooms
/join <r>  - Join a room
/create <r>- Create a room
/msg <u> <m> - Private message
/me <a>    - Emote action
/stats     - Server statistics
/clear     - Clear screen
/exit      - Leave chat
"""
            client['socket'].send(help_text.encode())
            
        elif cmd == '/users':
            with self.client_lock:
                users = [f"  • {c['username']} ({c['room']})" 
                        for c in self.clients.values()]
                text = f"\nONLINE ({len(users)}):\n" + "\n".join(users)
                client['socket'].send(text.encode())
                
        elif cmd == '/rooms':
            with self.client_lock:
                rooms = [f"  • {r} ({len(m)} users)" 
                        for r, m in self.rooms.items()]
                text = "\nROOMS:\n" + "\n".join(rooms)
                client['socket'].send(text.encode())
                
        elif cmd == '/join' and len(parts) > 1:
            new_room = parts[1]
            old_room = client['room']
            
            with self.client_lock:
                if client_id in self.rooms[old_room]:
                    self.rooms[old_room].remove(client_id)
                
                if new_room not in self.rooms:
                    self.rooms[new_room] = []
                self.rooms[new_room].append(client_id)
                client['room'] = new_room
            
            self.add_message('system', f"{client['username']} left {old_room}", old_room)
            self.add_message('system', f"{client['username']} joined {new_room}", new_room)
            client['socket'].send(f"\nJoined: {new_room}".encode())
            self.broadcast_user_list()
            
        elif cmd == '/create' and len(parts) > 1:
            new_room = parts[1]
            with self.client_lock:
                if new_room not in self.rooms:
                    self.rooms[new_room] = []
                    client['socket'].send(f"\nRoom '{new_room}' created".encode())
                    logger.info(f"Room '{new_room}' created by {client['username']}")
                else:
                    client['socket'].send(f"\nRoom '{new_room}' exists".encode())
                    
        elif cmd == '/msg' and len(parts) >= 3:
            target_user = parts[1]
            private_msg = ' '.join(parts[2:])
            
            with self.client_lock:
                target_id = None
                for cid, cinfo in self.clients.items():
                    if cinfo['username'] == target_user:
                        target_id = cid
                        break
                
                if target_id:
                    timestamp = datetime.now().strftime('%H:%M:%S')
                    to_target = f"\n[PM from {client['username']} @{timestamp}]: {private_msg}"
                    to_sender = f"\n[PM to {target_user} @{timestamp}]: {private_msg}"
                    
                    try:
                        self.clients[target_id]['socket'].send(to_target.encode())
                        client['socket'].send(to_sender.encode())
                    except:
                        client['socket'].send(f"\nCannot deliver to {target_user}".encode())
                else:
                    client['socket'].send(f"\nUser '{target_user}' not found".encode())
                    
        elif cmd == '/me' and len(parts) > 1:
            action = ' '.join(parts[1:])
            self.add_message('system', f"* {client['username']} {action}", client['room'])
            
        elif cmd == '/stats':
            uptime = datetime.now() - self.stats['start_time']
            stats_text = f"""
STATISTICS:
Uptime: {str(uptime).split('.')[0]}
Messages: {self.stats['total_messages']}
Connections: {self.stats['total_connections']}
Current users: {len(self.clients)}
Peak users: {self.stats['peak_clients']}
Rooms: {len(self.rooms)}
"""
            client['socket'].send(stats_text.encode())
            
        elif cmd == '/clear':
            client['socket'].send("\033[2J\033[H".encode())
            
        elif cmd == '/exit':
            client['socket'].send("/exit".encode())
            raise Exception("Client exit")
    
    def remove_client(self, client_id, username):
        """Remove client and cleanup"""
        with self.client_lock:
            if client_id in self.clients:
                room = self.clients[client_id]['room']
                
                if client_id in self.rooms[room]:
                    self.rooms[room].remove(client_id)
                
                if room != 'general' and len(self.rooms[room]) == 0:
                    del self.rooms[room]
                
                del self.clients[client_id]
                logger.info(f"{username} disconnected - {len(self.clients)} remaining")
                
                if username:
                    self.add_message('system', f"{username} left the chat", room)
                    self.broadcast_user_list()
    
    def broadcast_user_list(self):
        """Send updated user list to all"""
        with self.client_lock:
            users = ','.join([c['username'] for c in self.clients.values()])
            for client_id in self.clients:
                try:
                    self.clients[client_id]['socket'].send(f"/USERS {users}".encode())
                except:
                    pass
    
    def signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Signal {signum} received, shutting down...")
        self.running = False
        self.shutdown()
    
    def shutdown(self):
        """Graceful shutdown"""
        logger.info("Shutting down...")
        
        with self.client_lock:
            for client_id, client in self.clients.items():
                try:
                    client['socket'].send("\nSERVER SHUTTING DOWN...\n".encode())
                    client['socket'].close()
                except:
                    pass
            self.clients.clear()
        
        if self.server_socket:
            self.server_socket.close()
        
        if self.stats['start_time']:
            uptime = datetime.now() - self.stats['start_time']
            print("\n" + "="*50)
            print("SERVER SHUTDOWN")
            print("="*50)
            print(f"Uptime: {str(uptime).split('.')[0]}")
            print(f"Messages: {self.stats['total_messages']}")
            print(f"Connections: {self.stats['total_connections']}")
            print(f"Peak users: {self.stats['peak_clients']}")
            print("="*50)
        
        sys.exit(0)


def main():
    parser = argparse.ArgumentParser(description='Chat Server')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind')
    parser.add_argument('--port', type=int, default=5555, help='Port to listen')
    args = parser.parse_args()
    
    server = ChatServer(host=args.host, port=args.port)
    server.start()


if __name__ == "__main__":
    main()