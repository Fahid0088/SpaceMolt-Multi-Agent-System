"""Describe nested SDK failures without printing requests, secrets or instances."""
from scripts.evidence import scrub
import re


def error_details(error):
    details=[]
    seen=set()
    def visit(exc):
        if id(exc) in seen:
            return
        seen.add(id(exc))
        if isinstance(exc,BaseExceptionGroup):
            for child in exc.exceptions:
                visit(child)
            return
        name=type(exc).__name__
        module=type(exc).__module__
        if module.startswith('jsonschema'):
            # ValidationError.__str__ includes the entire rejected instance,
            # which for login includes the password. Never render it.
            path='.'.join(str(x) for x in getattr(exc,'absolute_path',[])) or '(root)'
            message='Schema validation failed at '+path+'; constraint='+str(getattr(exc,'validator','unknown'))
        elif name in ('HTTPStatusError',):
            response=getattr(exc,'response',None)
            message='HTTP '+str(getattr(response,'status_code','unknown'))+' from SpaceMolt'
        elif isinstance(exc,(TimeoutError,ConnectionError,OSError,TypeError,ValueError,RuntimeError)) or module.startswith(('httpx','httpcore','ssl','socket')):
            message=str(scrub(str(exc)))[:240]
            if not message:
                message='Connection/request timed out' if 'Timeout' in name else 'No message supplied'
        elif module.startswith('enterprise'):
            message=str(scrub(str(exc)))[:240]
        else:
            message='SDK request failed; see the exception type'
        item={'type':name,'message':message}
        if item not in details:
            details.append(item)
        if exc.__cause__ is not None:
            visit(exc.__cause__)
    visit(error)
    return details


def explain_error(error):
    return '; '.join(item['type']+': '+item['message'] for item in error_details(error))


def credentials_rejected(error):
    text=explain_error(error).lower()
    return bool(re.search(
        r'invalid_credentials|invalid_password|invalid_login|authentication_failed|'
        r'(?:invalid|incorrect|wrong)\s+(?:username\s+or\s+)?(?:password|credentials)|'
        r'(?:username\s+or\s+)?password\s+(?:is\s+)?(?:incorrect|invalid|wrong)',text))


def connection_failure(error):
    details=error_details(error)
    return any(item['type'] in ('ConnectTimeout','ConnectError','ConnectionError') for item in details) or any(
        'MCP connection / initialization / discovery failed' in item['message'] for item in details)
