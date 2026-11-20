"""Read-only DNS/TCP/TLS/HTTP probe. No account access or gameplay."""
import json
import socket
import ssl
import time
import asyncio
from concurrent.futures import ThreadPoolExecutor

HOST='game.spacemolt.com'


def socket_probe():
    stage='DNS'
    start=time.monotonic()
    try:
        addresses=sorted({row[4][0] for row in socket.getaddrinfo(HOST,443,type=socket.SOCK_STREAM)})
        stage='TCP port 443'
        with socket.create_connection((HOST,443),timeout=8) as raw:
            stage='TLS handshake (certificate verification enabled)'
            with ssl.create_default_context().wrap_socket(raw,server_hostname=HOST) as connection:
                return {'probe':'socket','dns':addresses,'result':'PASS','tls':connection.version(),'seconds':round(time.monotonic()-start,2)}
    except Exception as exc:
        return {'probe':'socket','failed_stage':stage,'error':type(exc).__name__,
                'detail':str(exc)[:180],'seconds':round(time.monotonic()-start,2)}


def http_probe():
    import httpx2
    start=time.monotonic()
    try:
        with httpx2.Client(timeout=httpx2.Timeout(8)) as client:
            response=client.get('https://'+HOST+'/health')
            return {'probe':'public HTTPS health','status':response.status_code,'seconds':round(time.monotonic()-start,2)}
    except Exception as exc:
        return {'probe':'public HTTPS health','error':type(exc).__name__,
                'detail':str(exc)[:180],'seconds':round(time.monotonic()-start,2)}


def native_http_probe():
    import http.client
    connection=http.client.HTTPSConnection(HOST,timeout=10,context=ssl.create_default_context())
    try:
        connection.request('GET','/health')
        response=connection.getresponse()
        return {'probe':'stdlib HTTPS','status':response.status}
    except Exception as exc:
        return {'probe':'stdlib HTTPS','error':type(exc).__name__,'detail':str(exc)[:180]}
    finally:
        connection.close()


def system_context_probe():
    import httpx2
    try:
        with httpx2.Client(verify=ssl.create_default_context(),timeout=10) as client:
            response=client.get('https://'+HOST+'/health')
            return {'probe':'httpx2 system SSL context','status':response.status_code}
    except Exception as exc:
        return {'probe':'httpx2 system SSL context','error':type(exc).__name__,'detail':str(exc)[:180]}


def tls12_probe():
    import httpx2
    context=ssl.create_default_context()
    context.maximum_version=ssl.TLSVersion.TLSv1_2
    try:
        with httpx2.Client(verify=context,timeout=10) as client:
            response=client.get('https://'+HOST+'/health')
            return {'probe':'httpx2 TLS 1.2','status':response.status_code}
    except Exception as exc:
        return {'probe':'httpx2 TLS 1.2','error':type(exc).__name__,'detail':str(exc)[:180]}


def async_http_probe(selector=False):
    import httpx2
    async def check():
        try:
            async with httpx2.AsyncClient(timeout=10) as client:
                response=await client.get('https://'+HOST+'/health')
                return {'probe':'async HTTPS '+('selector' if selector else 'default'),'status':response.status_code}
        except Exception as exc:
            return {'probe':'async HTTPS '+('selector' if selector else 'default'),'error':type(exc).__name__,'detail':str(exc)[:180]}
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop if selector else None) as runner:
        return runner.run(check())


if __name__=='__main__':
    import sys
    probes=[lambda:async_http_probe(False),lambda:async_http_probe(True)] if '--async-only' in sys.argv else [socket_probe,http_probe,native_http_probe,system_context_probe,tls12_probe]
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(lambda fn:fn(),probes))
    print(json.dumps(results,indent=2))
    raise SystemExit(0 if all(x.get('result')=='PASS' or x.get('status')==200 for x in results) else 1)
