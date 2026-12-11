"""Standalone NVIDIA EGL pixel canary, not Isaac or a physics/dataset test."""
import ctypes,datetime,hashlib,json,os,pathlib,sys,time
import numpy as np
from OpenGL import EGL,GL
R=pathlib.Path('/opt/data/private/datafarm-i04-resume-20261211')
out=pathlib.Path(sys.argv[1]);out.mkdir(exist_ok=False)
started=time.monotonic();display=EGL.EGL_NO_DISPLAY;surface=EGL.EGL_NO_SURFACE;context=EGL.EGL_NO_CONTEXT
report={'schema':'datafarm.nvidia-egl-pixel-canary/1','started_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Standalone EGL OpenGL pbuffer clear/readback only; not Isaac/RTX/physics/Episode','environment':{k:os.environ.get(k) for k in ['PYOPENGL_PLATFORM','__EGL_VENDOR_LIBRARY_FILENAMES','VK_ICD_FILENAMES','LD_LIBRARY_PATH','XDG_RUNTIME_DIR']},'source_sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),'python':sys.executable,'status':'FAIL'}
try:
 query=EGL.eglGetProcAddress(b'eglQueryDevicesEXT');getdisplay=EGL.eglGetProcAddress(b'eglGetPlatformDisplayEXT')
 if not query or not getdisplay:raise RuntimeError('EGL device discovery extension unavailable')
 query=ctypes.CFUNCTYPE(ctypes.c_uint,ctypes.c_int,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_int))(query)
 getdisplay=ctypes.CFUNCTYPE(EGL.EGLDisplay,ctypes.c_uint,ctypes.c_void_p,ctypes.POINTER(ctypes.c_int))(getdisplay)
 devices=(ctypes.c_void_p*16)();count=ctypes.c_int();assert query(16,devices,ctypes.byref(count))
 report['device_count']=count.value
 if count.value!=1:raise RuntimeError('Require one explicitly enumerated device, not automatic selection')
 display=getdisplay(0x313F,devices[0],None);major=ctypes.c_int();minor=ctypes.c_int()
 assert EGL.eglInitialize(display,major,minor)
 report['egl_version']=[major.value,minor.value]
 report['egl_vendor']=EGL.eglQueryString(display,EGL.EGL_VENDOR).decode()
 attrs=(EGL.EGLint*15)(EGL.EGL_SURFACE_TYPE,EGL.EGL_PBUFFER_BIT,EGL.EGL_RENDERABLE_TYPE,EGL.EGL_OPENGL_BIT,EGL.EGL_RED_SIZE,8,EGL.EGL_GREEN_SIZE,8,EGL.EGL_BLUE_SIZE,8,EGL.EGL_ALPHA_SIZE,8,EGL.EGL_DEPTH_SIZE,16,EGL.EGL_NONE)
 configs=(EGL.EGLConfig*1)();n=EGL.EGLint();assert EGL.eglChooseConfig(display,attrs,configs,1,n) and n.value
 assert EGL.eglBindAPI(EGL.EGL_OPENGL_API)
 context=EGL.eglCreateContext(display,configs[0],EGL.EGL_NO_CONTEXT,(EGL.EGLint*1)(EGL.EGL_NONE));assert context!=EGL.EGL_NO_CONTEXT
 surface=EGL.eglCreatePbufferSurface(display,configs[0],(EGL.EGLint*5)(EGL.EGL_WIDTH,32,EGL.EGL_HEIGHT,32,EGL.EGL_NONE));assert surface!=EGL.EGL_NO_SURFACE
 assert EGL.eglMakeCurrent(display,surface,surface,context)
 report['gl_vendor']=GL.glGetString(GL.GL_VENDOR).decode();report['gl_renderer']=GL.glGetString(GL.GL_RENDERER).decode();report['gl_version']=GL.glGetString(GL.GL_VERSION).decode()
 if report['gl_vendor']!='NVIDIA Corporation' or 'RTX 5090' not in report['gl_renderer']:raise RuntimeError('No CPU/Mesa or wrong GPU permitted')
 GL.glViewport(0,0,32,32);GL.glClearColor(1.,0.,0.,1.);GL.glClear(GL.GL_COLOR_BUFFER_BIT);GL.glFinish()
 pixels=GL.glReadPixels(0,0,32,32,GL.GL_RGBA,GL.GL_UNSIGNED_BYTE);array=np.frombuffer(pixels,dtype=np.uint8).reshape(32,32,4)
 assert np.all(array==[255,0,0,255]);assert GL.glGetError()==GL.GL_NO_ERROR
 from PIL import Image
 Image.fromarray(array).save(out/'red-pbuffer.png')
 report['pixels']={'shape':list(array.shape),'rgba_unique':np.unique(array.reshape(-1,4),axis=0).tolist(),'bytes_sha256':hashlib.sha256(array.tobytes()).hexdigest(),'png_sha256':hashlib.sha256((out/'red-pbuffer.png').read_bytes()).hexdigest()}
 report['status']='PASS'
except Exception as exc:
 report['error']={'type':type(exc).__name__,'message':str(exc)[:1000]}
finally:
 try:
  if display!=EGL.EGL_NO_DISPLAY:
   EGL.eglMakeCurrent(display,EGL.EGL_NO_SURFACE,EGL.EGL_NO_SURFACE,EGL.EGL_NO_CONTEXT)
   if surface!=EGL.EGL_NO_SURFACE:EGL.eglDestroySurface(display,surface)
   if context!=EGL.EGL_NO_CONTEXT:EGL.eglDestroyContext(display,context)
   EGL.eglTerminate(display)
 except Exception as exc:report['cleanup_error']=str(exc);report['status']='FAIL'
 report['elapsed_s']=time.monotonic()-started
 (out/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
sys.exit(0 if report['status']=='PASS' else 1)