import sys,traceback; sys.excepthook=lambda t,v,b: open('jarvis_error.txt','a',encoding='utf-8').write(''.join(traceback.format_exception(t,v,b))); import main
