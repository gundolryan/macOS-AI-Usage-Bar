#!/usr/bin/env python3
"""Read subscription quota through the installed Claude Code process."""
import datetime, json, os, selectors, shutil, subprocess, time

def extract_windows(payload):
    """Normalize account limits without treating a missing window as zero."""
    rates=payload.get('rate_limits') or {}
    if not isinstance(rates,dict): return {}
    result={}
    for key,kind in (('five_hour','session'),('seven_day','weekly_all')):
        entry=rates.get(key)
        if not isinstance(entry,dict) or not isinstance(entry.get('utilization'),(int,float)):
            rows=rates.get('limits') or []
            entry=next((row for row in rows if isinstance(row,dict) and row.get('kind')==kind), None) if isinstance(rows,list) else None
        if not isinstance(entry,dict): continue
        used=entry.get('utilization') if isinstance(entry.get('utilization'),(int,float)) else entry.get('percent')
        if not isinstance(used,(int,float)) or isinstance(used,bool): continue
        reset=entry.get('resets_at'); stamp=None
        if isinstance(reset,(int,float)) and not isinstance(reset,bool): stamp=reset
        elif isinstance(reset,str):
            try: stamp=datetime.datetime.fromisoformat(reset.replace('Z','+00:00')).timestamp()
            except ValueError: pass
        result[key]={'used_percentage':used,'resets_at':stamp}
    return result

def main():
    exe = shutil.which('claude')
    if not exe:
        return {'error': 'Claude Code CLI를 찾을 수 없습니다.'}
    p = subprocess.Popen([exe, '-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--no-session-persistence', '--safe-mode', '--tools', '', '--strict-mcp-config'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    try:
        def send(o):
            p.stdin.write((json.dumps(o)+'\n').encode()); p.stdin.flush()
        send({'type':'control_request','request_id':'init','request':{'subtype':'initialize','hooks':{}}})
        send({'type':'control_request','request_id':'usage','request':{'subtype':'get_usage','skip_behaviors':True}})
        sel=selectors.DefaultSelector(); sel.register(p.stdout,selectors.EVENT_READ); buf=b''; deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            if not sel.select(max(0,deadline-time.monotonic())): break
            chunk=os.read(p.stdout.fileno(),65536)
            if not chunk: break
            buf+=chunk
            while b'\n' in buf:
                line,buf=buf.split(b'\n',1)
                try: obj=json.loads(line)
                except (ValueError,UnicodeDecodeError): continue
                if obj.get('type')!='control_response': continue
                response=obj.get('response') or {}
                if response.get('request_id') != 'usage': continue
                if response.get('subtype') != 'success': return {'error':'Claude 사용량 조회에 실패했습니다.'}
                payload=response.get('response') or {}
                windows=extract_windows(payload)
                if not windows:
                    try:
                        status=subprocess.run([exe,'auth','status'],capture_output=True,text=True,timeout=5)
                        auth=json.loads(status.stdout)
                        if auth.get('loggedIn') is False:
                            return {'error':'Claude Code 로그인이 필요합니다. 터미널에서 claude auth login을 실행하세요.'}
                    except (OSError, subprocess.TimeoutExpired, ValueError):
                        pass
                    return {'error':'Claude 주간 사용량을 가져오지 못했습니다. 로그인 계정과 Claude Code 버전을 확인하세요.'}
                return {'rate_limits':windows, 'updated_at':time.time()}

        return {'error':'Claude Code 응답 시간이 초과되었습니다.'}
    finally:
        p.terminate()
        try: p.wait(timeout=2)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
if __name__ == '__main__':
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Exception:
        print(json.dumps({'error':'Claude Code 연결을 시작할 수 없습니다.'}, ensure_ascii=False))
