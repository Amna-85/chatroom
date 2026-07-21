#!/usr/bin/env python3
"""
CHAT ROOM CLIENT - Command Line Interface
"""

import socket
import threading
import sys
import time

class ChatClient:
    def __init__(self, host='localhost', port=5555):
        self.host = host
        self.port = port
        self.socket = None
        self.running = False
        self.username = None
    
    def connect(self):
        """Connect to server"""
        print("\n" + "="*50)
        print("CHAT ROOM CLIENT")
        print("="*50)
        
        # Get username
        while not self.username:
            self.username = input("\nUsername: ").strip()
            if not self.username:
                print("Username required!")
        
        try:
            # Connect
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((self.host, self.port))
            self.running = True
            
            # Handle username prompt
            data = self.socket.recv(1024).decode()
            if data == "USERNAME":
                self.socket.send(self.username.encode())
            
            # Check response
            response = self.socket.recv(4096).decode()
            if response.startswith("ERROR"):
                print(f"\n{response}")
                return
            
            print(response)
            
            # Start receive thread
            receive_thread = threading.Thread(target=self.receive_messages, daemon=True)
            receive_thread.start()
            
            # Main input loop
            self.send_loop()
            
        except ConnectionRefusedError:
            print(f"\nCannot connect to {self.host}:{self.port}")
            print("Is the server running?")
        except Exception as e:
            print(f"\nError: {e}")
    
    def receive_messages(self):
        """Receive and display messages"""
        while self.running:
            try:
                message = self.socket.recv(4096).decode()
                if not message:
                    break
                
                if message == "/exit":
                    print("\nDisconnected")
                    self.running = False
                    break
                elif message.startswith("/USERS"):
                    # Update user list silently
                    pass
                else:
                    # Print message and restore prompt
                    sys.stdout.write(f"\r{message}\n> ")
                    sys.stdout.flush()
                    
            except:
                break
        
        self.running = False
    
    def send_loop(self):
        """Main input and send loop"""
        print("\n" + "="*50)
        print("CONNECTED!")
        print("="*50)
        print("Type /help for commands")
        print("Type /exit to quit")
        print("="*50 + "\n")
        
        while self.running:
            try:
                message = input("> ").strip()
                
                if not message:
                    continue
                
                if message == '/exit':
                    self.socket.send("/exit".encode())
                    break
                
                self.socket.send(message.encode())
                
            except KeyboardInterrupt:
                print("\n Exiting...")
                break
            except:
                break
        
        self.disconnect()
    
    def disconnect(self):
        """Disconnect from server"""
        self.running = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        print("\nGoodbye!")


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Chat Client')
    parser.add_argument('--host', default='localhost', help='Server host')
    parser.add_argument('--port', type=int, default=5555, help='Server port')
    args = parser.parse_args()
    
    client = ChatClient(host=args.host, port=args.port)
    client.connect()


if __name__ == "__main__":
    main()