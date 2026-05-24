#!/usr/bin/env python3
import sqlite3
import json
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, timedelta

DB_FILE = 'schedule.db'
PORT = 8080

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            title TEXT NOT NULL,
            note TEXT,
            completed INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def dict_from_row(row):
    now = datetime.now()
    scheduled_dt = datetime.strptime(f"{row['date']} {row['time']}", '%Y-%m-%d %H:%M')
    is_overdue = scheduled_dt < now and row['completed'] != 1
    return {
        'id': row['id'],
        'date': row['date'],
        'time': row['time'],
        'title': row['title'],
        'note': row['note'],
        'completed': row['completed'] == 1,
        'is_overdue': is_overdue
    }

class ScheduleHandler(BaseHTTPRequestHandler):
    def _set_headers(self, content_type='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-type', content_type)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_OPTIONS(self):
        self._set_headers()

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/' or path == '/index.html':
            self._serve_static('index.html')
        elif path == '/api/schedules':
            self._get_schedules()
        elif path == '/api/schedules/overview':
            self._get_overview()
        else:
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Not found'}).encode('utf-8'))

    def _serve_static(self, filename):
        if os.path.exists(filename):
            self._set_headers(content_type='text/html; charset=utf-8')
            with open(filename, 'r', encoding='utf-8') as f:
                self.wfile.write(f.read().encode('utf-8'))
        else:
            self._set_headers(status=404)
            self.wfile.write(b'Not found')

    def _get_schedules(self):
        conn = get_db_connection()
        cursor = conn.cursor()
        today = datetime.now().strftime('%Y-%m-%d')
        cursor.execute('''
            SELECT * FROM schedules 
            WHERE date >= ? 
            ORDER BY date ASC, time ASC
        ''', (today,))
        rows = cursor.fetchall()
        conn.close()
        schedules = [dict_from_row(row) for row in rows]
        self._set_headers()
        self.wfile.write(json.dumps(schedules, ensure_ascii=False).encode('utf-8'))

    def _get_overview(self):
        conn = get_db_connection()
        cursor = conn.cursor()
        today = datetime.now()
        dates = []
        for i in range(7):
            d = today + timedelta(days=i)
            dates.append(d.strftime('%Y-%m-%d'))
        
        overview = []
        for d in dates:
            cursor.execute('''
                SELECT COUNT(*) as total,
                       SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) as completed
                FROM schedules 
                WHERE date = ?
            ''', (d,))
            row = cursor.fetchone()
            overview.append({
                'date': d,
                'total': row['total'],
                'completed': row['completed'] if row['completed'] else 0
            })
        conn.close()
        self._set_headers()
        self.wfile.write(json.dumps(overview, ensure_ascii=False).encode('utf-8'))

    def do_POST(self):
        path = self.path.split('?')[0]
        if path == '/api/schedules':
            self._add_schedule()
        else:
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Not found'}).encode('utf-8'))

    def _add_schedule(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8')
        data = json.loads(body)
        
        required_fields = ['date', 'time', 'title']
        for field in required_fields:
            if field not in data:
                self._set_headers(status=400)
                self.wfile.write(json.dumps({'error': f'Missing field: {field}'}).encode('utf-8'))
                return
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO schedules (date, time, title, note)
            VALUES (?, ?, ?, ?)
        ''', (data['date'], data['time'], data['title'], data.get('note', '')))
        conn.commit()
        new_id = cursor.lastrowid
        
        cursor.execute('SELECT * FROM schedules WHERE id = ?', (new_id,))
        row = cursor.fetchone()
        conn.close()
        
        self._set_headers(status=201)
        self.wfile.write(json.dumps(dict_from_row(row), ensure_ascii=False).encode('utf-8'))

    def do_PUT(self):
        path = self.path.split('?')[0]
        if path.startswith('/api/schedules/'):
            parts = path.split('/')
            schedule_id = parts[-1]
            if schedule_id == 'toggle':
                self._toggle_complete()
            else:
                self._update_schedule(schedule_id)
        else:
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Not found'}).encode('utf-8'))

    def _toggle_complete(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8')
        data = json.loads(body)
        schedule_id = data.get('id')
        
        if not schedule_id:
            self._set_headers(status=400)
            self.wfile.write(json.dumps({'error': 'Missing id'}).encode('utf-8'))
            return
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM schedules WHERE id = ?', (schedule_id,))
        row = cursor.fetchone()
        
        if not row:
            conn.close()
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Schedule not found'}).encode('utf-8'))
            return
        
        new_status = 0 if row['completed'] == 1 else 1
        cursor.execute('UPDATE schedules SET completed = ? WHERE id = ?', (new_status, schedule_id))
        conn.commit()
        
        cursor.execute('SELECT * FROM schedules WHERE id = ?', (schedule_id,))
        row = cursor.fetchone()
        conn.close()
        
        self._set_headers()
        self.wfile.write(json.dumps(dict_from_row(row), ensure_ascii=False).encode('utf-8'))

    def _update_schedule(self, schedule_id):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length).decode('utf-8')
        data = json.loads(body)
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM schedules WHERE id = ?', (schedule_id,))
        row = cursor.fetchone()
        
        if not row:
            conn.close()
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Schedule not found'}).encode('utf-8'))
            return
        
        cursor.execute('''
            UPDATE schedules SET date = ?, time = ?, title = ?, note = ?
            WHERE id = ?
        ''', (
            data.get('date', row['date']),
            data.get('time', row['time']),
            data.get('title', row['title']),
            data.get('note', row['note']),
            schedule_id
        ))
        conn.commit()
        
        cursor.execute('SELECT * FROM schedules WHERE id = ?', (schedule_id,))
        row = cursor.fetchone()
        conn.close()
        
        self._set_headers()
        self.wfile.write(json.dumps(dict_from_row(row), ensure_ascii=False).encode('utf-8'))

    def do_DELETE(self):
        path = self.path.split('?')[0]
        if path.startswith('/api/schedules/'):
            parts = path.split('/')
            schedule_id = parts[-1]
            self._delete_schedule(schedule_id)
        else:
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Not found'}).encode('utf-8'))

    def _delete_schedule(self, schedule_id):
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM schedules WHERE id = ?', (schedule_id,))
        conn.commit()
        affected = cursor.rowcount
        conn.close()
        
        if affected == 0:
            self._set_headers(status=404)
            self.wfile.write(json.dumps({'error': 'Schedule not found'}).encode('utf-8'))
        else:
            self._set_headers()
            self.wfile.write(json.dumps({'message': 'Deleted successfully'}).encode('utf-8'))

    def log_message(self, format, *args):
        pass

def main():
    init_db()
    server_address = ('127.0.0.1', PORT)
    httpd = HTTPServer(server_address, ScheduleHandler)
    print(f'Schedule server running at http://localhost:{PORT}')
    print('Press Ctrl+C to stop')
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nServer stopped')
        httpd.server_close()

if __name__ == '__main__':
    main()
