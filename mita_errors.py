"""Common error metadata for local workers and HTTP calls; no automatic model switching."""

class WorkerError(RuntimeError):
    def __init__(self,message,code='worker_error',retryable=False,worker=None,log=None):
        super().__init__(message);self.code=code;self.retryable=bool(retryable);self.worker=worker;self.log=log


def describe_error(error,stage=None):
    names={cls.__name__ for cls in type(error).__mro__}
    message=str(error);lower=message.lower()
    code=getattr(error,'code',None);retryable=getattr(error,'retryable',None)
    status=getattr(getattr(error,'response',None),'status_code',None)
    if code is None:
        if status is not None:
            code='http_'+str(status);retryable=status in (408,429,499) or 500<=status<600
        elif 'out of memory' in lower or 'OutOfMemoryError' in names:code='out_of_memory';retryable=False
        elif isinstance(error,(FileNotFoundError,ModuleNotFoundError,ImportError)):code='missing_dependency_or_file';retryable=False
        elif isinstance(error,(ValueError,TypeError,KeyError)):code='invalid_input_or_response';retryable=False
        elif any('Timeout' in n for n in names):code='timeout';retryable=True
        elif any('ConnectionError' in n for n in names) or isinstance(error,(ConnectionError,BrokenPipeError)):
            code='connection';retryable=True
        else:code='runtime_error';retryable=False
    # Report the underlying transport cause without an unbounded exception-chain walk.
    root=error;seen={id(error)}
    for _ in range(10):
        cause=getattr(root,'__cause__',None)
        if cause is None or id(cause) in seen:break
        root=cause;seen.add(id(root))
    data=dict(stage=stage,code=code,retryable=bool(retryable),type=type(error).__name__,message=message[:1500])
    if root is not error:data['cause']=str(root)[:500]
    if status is not None:data['http_status']=status
    if getattr(error,'log',None):data['worker_log']=str(error.log)
    return data


def retry_llm(data,attempt,elapsed):
    # Never turn a long stalled request into another long wait. No retries after output.
    return attempt==0 and elapsed<10 and data['retryable'] and data['code']!='timeout'
