"""Inspect public MCP initialization response without authentication."""
import json
import httpx2

payload={'jsonrpc':'2.0','id':1,'method':'initialize','params':{
    'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'assignment-diagnostic','version':'1.0'}}}


def main():
    with httpx2.Client(timeout=10) as client:
        with client.stream('POST','https://game.spacemolt.com/mcp/v2',json=payload,
                           headers={'Accept':'application/json, text/event-stream'}) as response:
            print('HTTP:',response.status_code,'type:',response.headers.get('content-type'),flush=True)
            if 'text/event-stream' in response.headers.get('content-type',''):
                for line in response.iter_lines():
                    if line.startswith('data:'):
                        data=json.loads(line[5:])
                        break
                else:
                    raise RuntimeError('No SSE result returned')
            else:
                data=json.loads(response.read())
            result=data.get('result',{})
            print(json.dumps({'protocolVersion':result.get('protocolVersion'),'serverInfo':result.get('serverInfo'),
                              'error':data.get('error')},indent=2))


if __name__=='__main__':
    main()
