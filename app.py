#!/usr/bin/env python3
"""
CHAT ROOM - With File Sharing & User Profiles
"""

from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit
from datetime import datetime
import uuid
import json
import os
from threading import Lock

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
app.config['MAX_CONTENT_LENGTH'] = 50 * 1024 * 1024  # 50MB max file size

socketio = SocketIO(app, cors_allowed_origins="*")

# Data files
MESSAGES_FILE = 'messages.json'
PRIVATE_MESSAGES_FILE = 'private_messages.json'
USERS_FILE = 'users.json'
BLOCKS_FILE = 'blocks.json'
REACTIONS_FILE = 'reactions.json'
PROFILES_FILE = 'profiles.json'

# Lock for file operations
file_lock = Lock()

# In-memory storage
users = {}
messages = []
private_messages = []
message_reactions = {}
blocked_users = {}
user_profiles = {}  # {username: {'avatar': str, 'display_name': str, 'status': str, 'bio': str}}

avatars = ['😀', '😎', '🥳', '🦄', '🐧', '🐍', '🚀', '💻', '🎮', '📚']

# ========== FILE OPERATIONS ==========

def load_data():
    global messages, private_messages, message_reactions, blocked_users, user_profiles, users
    
    with file_lock:
        # Load public messages
        if os.path.exists(MESSAGES_FILE):
            try:
                with open(MESSAGES_FILE, 'r') as f:
                    messages = json.load(f)
            except:
                messages = []
        
        # Load private messages
        if os.path.exists(PRIVATE_MESSAGES_FILE):
            try:
                with open(PRIVATE_MESSAGES_FILE, 'r') as f:
                    private_messages = json.load(f)
            except:
                private_messages = []
        
        # Load reactions
        if os.path.exists(REACTIONS_FILE):
            try:
                with open(REACTIONS_FILE, 'r') as f:
                    message_reactions = json.load(f)
            except:
                message_reactions = {}
        
        # Load blocks
        if os.path.exists(BLOCKS_FILE):
            try:
                with open(BLOCKS_FILE, 'r') as f:
                    blocked_users = json.load(f)
            except:
                blocked_users = {}
        
        # Load user profiles
        if os.path.exists(PROFILES_FILE):
            try:
                with open(PROFILES_FILE, 'r') as f:
                    user_profiles = json.load(f)
            except:
                user_profiles = {}

def save_messages():
    with file_lock:
        with open(MESSAGES_FILE, 'w') as f:
            json.dump(messages[-500:], f, indent=2)

def save_private_messages():
    with file_lock:
        with open(PRIVATE_MESSAGES_FILE, 'w') as f:
            json.dump(private_messages[-500:], f, indent=2)

def save_reactions():
    with file_lock:
        with open(REACTIONS_FILE, 'w') as f:
            json.dump(message_reactions, f, indent=2)

def save_blocks():
    with file_lock:
        with open(BLOCKS_FILE, 'w') as f:
            json.dump(blocked_users, f, indent=2)

def save_profiles():
    with file_lock:
        with open(PROFILES_FILE, 'w') as f:
            json.dump(user_profiles, f, indent=2)

load_data()

@app.route('/')
def index():
    return render_template('chat.html')

def get_username_by_sid(sid):
    for username, info in users.items():
        if info['sid'] == sid:
            return username
    return None

def is_blocked(sender, receiver):
    if receiver in blocked_users and sender in blocked_users[receiver]:
        return True
    return False

def get_conversation_id(user1, user2):
    return sorted([user1, user2])[0] + '___' + sorted([user1, user2])[1]

@socketio.on('join')
def handle_join(data):
    username = data['username']
    
    if username in users:
        emit('join_error', {'error': 'Username taken!'})
        return
    
    # Get or create user profile
    if username not in user_profiles:
        avatar = avatars[len(users) % len(avatars)]
        user_profiles[username] = {
            'avatar': avatar,
            'display_name': username,
            'status': 'Online',
            'bio': 'Chat with me!'
        }
        save_profiles()
    
    users[username] = {'sid': request.sid, 'avatar': user_profiles[username]['avatar']}
    
    if username not in blocked_users:
        blocked_users[username] = []
        save_blocks()
    
    print(f'✅ {username} joined (Total: {len(users)})')
    
    # Send public message history
    for msg in messages[-100:]:
        emit('old_message', msg)
    
    # Send user list with profiles
    user_list = get_all_users_with_profiles()
    socketio.emit('users_list', {'users': user_list})
    
    # Send private messages for this user
    user_private_msgs = [msg for msg in private_messages 
                         if msg.get('recipient') == username or msg.get('username') == username]
    for msg in user_private_msgs[-100:]:
        emit('private_message_history', msg)
    
    # Send block list
    emit('block_list_update', {'blocked_users': blocked_users.get(username, [])})
    
    # Send own profile
    emit('profile_update', {'profile': user_profiles[username]})
    
    # System message
    socketio.emit('system_message', {'text': f'{username} joined the chat', 'time': datetime.now().strftime('%I:%M %p')})

@socketio.on('send_message')
def handle_send_message(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    chat_type = data.get('chat_type', 'public')
    recipient = data.get('recipient', None)
    
    msg = {
        'id': str(uuid.uuid4())[:8],
        'username': username,
        'display_name': user_profiles[username]['display_name'],
        'message': data['message'],
        'time': datetime.now().strftime('%I:%M %p'),
        'timestamp': datetime.now().isoformat(),
        'avatar': user_profiles[username]['avatar'],
        'type': data.get('type', 'text'),
        'image': data.get('image', None),
        'voice': data.get('voice', None),
        'voiceMime': data.get('voiceMime', None),
        'file': data.get('file', None),
        'file_name': data.get('file_name', None),
        'file_size': data.get('file_size', None),
        'file_type': data.get('file_type', None),
        'chat_type': chat_type,
        'recipient': recipient
    }
    
    if chat_type == 'public':
        messages.append(msg)
        save_messages()
        socketio.emit('new_message', msg)
    
    elif chat_type == 'private' and recipient:
        if is_blocked(username, recipient) or is_blocked(recipient, username):
            emit('error_message', {'text': 'Cannot send - user blocked'})
            return
        
        conversation_id = get_conversation_id(username, recipient)
        msg['conversation_id'] = conversation_id
        private_messages.append(msg)
        save_private_messages()
        
        if recipient in users:
            socketio.emit('private_message', msg, room=users[recipient]['sid'])
        socketio.emit('private_message', msg, room=users[username]['sid'])
    
    print(f'💬 {username}: {data["message"][:30]}')

@socketio.on('update_profile')
def handle_update_profile(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    if 'avatar' in data:
        user_profiles[username]['avatar'] = data['avatar']
        if username in users:
            users[username]['avatar'] = data['avatar']
    
    if 'display_name' in data:
        user_profiles[username]['display_name'] = data['display_name']
    
    if 'status' in data:
        user_profiles[username]['status'] = data['status']
    
    if 'bio' in data:
        user_profiles[username]['bio'] = data['bio']
    
    save_profiles()
    
    # Broadcast updated user list
    socketio.emit('users_list', {'users': get_all_users_with_profiles()})
    
    # Send profile update to the user
    emit('profile_update', {'profile': user_profiles[username]})

@socketio.on('add_reaction')
def handle_add_reaction(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    message_id = data['message_id']
    reaction = data['reaction']
    
    if message_id not in message_reactions:
        message_reactions[message_id] = {}
    
    if reaction not in message_reactions[message_id]:
        message_reactions[message_id][reaction] = []
    
    if username in message_reactions[message_id][reaction]:
        message_reactions[message_id][reaction].remove(username)
        if not message_reactions[message_id][reaction]:
            del message_reactions[message_id][reaction]
    else:
        message_reactions[message_id][reaction].append(username)
    
    save_reactions()
    socketio.emit('reaction_update', {
        'message_id': message_id,
        'reactions': message_reactions.get(message_id, {})
    })

@socketio.on('delete_message')
def handle_delete_message(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    msg_id = data['message_id']
    
    for i, msg in enumerate(messages):
        if msg.get('id') == msg_id and msg['username'] == username:
            messages.pop(i)
            save_messages()
            socketio.emit('delete_message', {'message_id': msg_id})
            break
    
    for i, msg in enumerate(private_messages):
        if msg.get('id') == msg_id and msg['username'] == username:
            private_messages.pop(i)
            save_private_messages()
            socketio.emit('delete_message', {'message_id': msg_id})
            break
    
    if msg_id in message_reactions:
        del message_reactions[msg_id]
        save_reactions()

@socketio.on('block_user')
def handle_block_user(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    user_to_block = data['username']
    
    if user_to_block not in users and user_to_block not in user_profiles:
        emit('error_message', {'text': 'User not found'})
        return
    
    if user_to_block not in blocked_users[username]:
        blocked_users[username].append(user_to_block)
        save_blocks()
    
    emit('block_list_update', {'blocked_users': blocked_users[username]})
    socketio.emit('users_list', {'users': get_all_users_with_profiles()})

@socketio.on('unblock_user')
def handle_unblock_user(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    user_to_unblock = data['username']
    
    if user_to_unblock in blocked_users[username]:
        blocked_users[username].remove(user_to_unblock)
        save_blocks()
    
    emit('block_list_update', {'blocked_users': blocked_users[username]})
    socketio.emit('users_list', {'users': get_all_users_with_profiles()})

@socketio.on('typing')
def handle_typing(data):
    username = get_username_by_sid(request.sid)
    if not username:
        return
    
    chat_type = data.get('chat_type', 'public')
    recipient = data.get('recipient', None)
    
    if chat_type == 'private' and recipient:
        if recipient in users:
            emit('user_typing', {
                'username': user_profiles[username]['display_name'],
                'is_typing': data['is_typing'],
                'chat_type': 'private',
                'sender': username
            }, room=users[recipient]['sid'])
    else:
        for u, info in users.items():
            if u != username and not is_blocked(username, u):
                emit('user_typing', {
                    'username': user_profiles[username]['display_name'],
                    'is_typing': data['is_typing'],
                    'chat_type': 'public'
                }, room=info['sid'])

@socketio.on('disconnect')
def handle_disconnect():
    username = get_username_by_sid(request.sid)
    if username:
        del users[username]
        print(f'❌ {username} left (Total: {len(users)})')
        socketio.emit('users_list', {'users': get_all_users_with_profiles()})
        socketio.emit('system_message', {
            'text': f'{user_profiles[username]["display_name"]} left the chat',
            'time': datetime.now().strftime('%I:%M %p')
        })

def get_all_users_with_profiles():
    user_list = []
    for username in users:
        profile = user_profiles.get(username, {'avatar': '😀', 'display_name': username, 'status': 'Online', 'bio': ''})
        user_list.append({
            'username': username,
            'avatar': profile['avatar'],
            'display_name': profile['display_name'],
            'status': profile.get('status', 'Online'),
            'bio': profile.get('bio', '')
        })
    return user_list

if __name__ == '__main__':
    print('\n' + '='*60)
    print('🚀 CHAT SERVER RUNNING - With File Sharing & Profiles')
    print('='*60)
    print('📍 Open: http://localhost:5000')
    print('✨ NEW FEATURES:')
    print('   • File Sharing (Send any file type)')
    print('   • User Profiles (Click avatar to edit)')
    print('   • Display Names (Change how you appear)')
    print('   • Status Messages (Online/Away/Busy)')
    print('='*60 + '\n')
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)