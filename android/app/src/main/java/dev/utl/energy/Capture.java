package dev.utl.energy;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.content.res.Configuration;
import android.graphics.*;
import android.hardware.display.*;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.*;
import android.os.*;
import android.provider.Settings;
import android.util.DisplayMetrics;
import android.view.*;
import android.widget.*;
import com.google.android.gms.tasks.Tasks;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.text.*;
import com.google.mlkit.vision.text.latin.TextRecognizerOptions;
import java.util.concurrent.TimeUnit;

public final class Capture extends Service {
    static volatile boolean running;
    static volatile String state="화면 공유를 허용하면 추적 패널이 나타납니다.";
    private static final String CHANNEL="tracking";
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Counter count=new Counter();
    private WindowManager wm;
    private WindowManager.LayoutParams pos;
    private LinearLayout panel,buttons;
    private TextView summary;
    private View selector;
    private Rect number,bar;
    private MediaProjection share;
    private VirtualDisplay mirror;
    private HandlerThread worker;
    private ImageReader frames;
    private TextRecognizer recognizer;
    private int width,height,rotation;
    private volatile boolean stopped;
    private volatile Regions regions;
    private static final class Regions {
        final Rect digits,gauge;
        Regions(Rect digits,Rect gauge){this.digits=digits;this.gauge=gauge;}
    }
    private boolean paused;
    private long lastFrame=-1;
    private final Runnable frameWatch=new Runnable(){
        @Override public void run(){
            if(stopped||regions==null)return;
            long now=SystemClock.elapsedRealtime();
            count.expire(now);
            if(now-lastFrame>=3500)count.gap("화면 갱신 대기 · 공유 확인");
            render();ui.postDelayed(this,300);
        }
    };
    private long last;
    private final MediaProjection.Callback callback=new MediaProjection.Callback(){
        @Override public void onStop(){stopSelf();}
    };
    @Override public IBinder onBind(Intent intent){return null;}
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private void hint(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
    @Override public int onStartCommand(Intent intent,int flags,int id){
        if(intent==null||"STOP".equals(intent.getAction())){stopSelf();return START_NOT_STICKY;}
        if(share!=null){hint("이미 실행 중입니다.");return START_NOT_STICKY;}
        String stage="오버레이 권한";
        try{
            if(!Settings.canDrawOverlays(this))throw new IllegalStateException();
            stage="화면 공유 서비스";
            NotificationManager nm=getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel(CHANNEL,"체력 추적",NotificationManager.IMPORTANCE_LOW));
            PendingIntent quit=PendingIntent.getService(this,1,new Intent(this,Capture.class).setAction("STOP"),
                PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
            Notification notice=new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.ic_menu_view)
                .setContentTitle("UTL 체력 추적").setContentText("화면 공유 중 · 누르면 종료")
                .setOngoing(true).setContentIntent(quit).build();
            startForeground(17,notice,ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
            stage="화면 공유 승인";
            Intent grant=intent.getParcelableExtra("grant");
            share=getSystemService(MediaProjectionManager.class).getMediaProjection(Activity.RESULT_OK,grant);
            share.registerCallback(callback,ui);
            stage="디스플레이 설정";
            wm=getSystemService(WindowManager.class);
            if(Build.VERSION.SDK_INT>=30){
                Context display=createDisplayContext(wm.getDefaultDisplay());
                Context window=display.createWindowContext(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,null);
                wm=window.getSystemService(WindowManager.class);
            }
            DisplayMetrics metrics=new DisplayMetrics();
            wm.getDefaultDisplay().getRealMetrics(metrics);
            rotation=wm.getDefaultDisplay().getRotation();
            width=metrics.widthPixels;height=metrics.heightPixels;
            if(Build.VERSION.SDK_INT>=30){
                Rect screen=wm.getMaximumWindowMetrics().getBounds();
                width=screen.width();height=screen.height();
            }
            stage="숫자 인식기";
            worker=new HandlerThread("utl-ocr");worker.start();
            recognizer=TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS);
            stage="화면 캡처";
            frames=ImageReader.newInstance(width,height,PixelFormat.RGBA_8888,2);
            frames.setOnImageAvailableListener(this::read,new Handler(worker.getLooper()));
            mirror=share.createVirtualDisplay("UTL",width,height,metrics.densityDpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,frames.getSurface(),null,ui);
            if(mirror==null)throw new IllegalStateException();
            stage="패널 표시";
            showPanel();
            running=true;
            state="패널 실행 중 · 게임에서 ‘영역’을 눌러 주세요.";
        }catch(Exception e){
            state=stage+" 실패 · "+e.getClass().getSimpleName();
            hint(state);stopSelf();
        }
        return START_NOT_STICKY;
    }
    @Override public void onConfigurationChanged(Configuration c){
        super.onConfigurationChanged(c);
        if(wm!=null&&rotation!=wm.getDefaultDisplay().getRotation()){
            hint("화면 방향이 바뀌어 공유를 종료합니다. 다시 시작하세요.");stopSelf();
        }
    }
    private void read(ImageReader src){
        Regions active=regions;
        long t=SystemClock.elapsedRealtime();
        Bitmap digits,gauge;
        try(Image frame=src.acquireLatestImage()){
            if(frame==null||stopped||active==null||t-last<25)return;
            last=t;
            digits=Pixels.crop(frame,active.digits);
            gauge=Pixels.crop(frame,active.gauge);
        }catch(RuntimeException ex){if(active!=null)post(active,null,-1,t,"프레임 오류 · 영역 재지정");return;}
        if(digits==null||gauge==null){post(active,null,-1,t,"영역 재지정");return;}
        double fraction=Pixels.fraction(gauge);
        if(fraction<0||!Pixels.actual(digits)){
            post(active,null,-1,t,fraction<0?"바 영역 확인":"실제 숫자 대기");return;
        }
        try{
            int h=112,w=Math.round(h*(float)digits.getWidth()/digits.getHeight());
            Bitmap zoom=Bitmap.createScaledBitmap(digits,Math.min(1500,w),h,true);
            Text result=Tasks.await(recognizer.process(InputImage.fromBitmap(zoom,0)),2,TimeUnit.SECONDS);
            post(active,result.getText(),fraction,t,"");
        }catch(Exception ex){post(active,null,-1,t,"OCR 오류 · "+ex.getClass().getSimpleName());}
    }
    private void post(Regions active,String digits,double fraction,long t,String reason){
        ui.post(()->{
            if(stopped||regions!=active)return;
            lastFrame=SystemClock.elapsedRealtime();
            count.expire(t);
            if(digits==null)count.gap(reason);else count.sample(digits,fraction,t);
            render();
        });
    }
    private WindowManager.LayoutParams params(int w,int h){
        WindowManager.LayoutParams p=new WindowManager.LayoutParams(w,h,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,PixelFormat.TRANSLUCENT);
        p.gravity=Gravity.TOP|Gravity.LEFT;return p;
    }
    private Button button(String label,Runnable click){
        Button b=new Button(this);b.setText(label);b.setTextSize(12);b.setTextColor(Color.WHITE);
        b.setBackgroundColor(0xff303331);b.setMinWidth(0);b.setMinimumWidth(0);
        b.setPadding(dp(4),0,dp(4),0);b.setOnClickListener(v->click.run());
        return b;
    }
    private void row(Button... items){
        LinearLayout row=new LinearLayout(this);
        for(Button b:items){
            LinearLayout.LayoutParams spec=new LinearLayout.LayoutParams(0,dp(36),1);
            spec.setMargins(2,2,2,2);row.addView(b,spec);
        }
        buttons.addView(row);
    }
    private void showPanel(){
        panel=new LinearLayout(this);panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(3),dp(3),dp(3),dp(3));panel.setBackgroundColor(0xf517191b);
        summary=new TextView(this);summary.setTextColor(0xffffe13a);summary.setTextSize(14);
        summary.setGravity(Gravity.CENTER);summary.setPadding(0,dp(6),0,dp(6));
        summary.setOnTouchListener(new View.OnTouchListener(){
            float x,y;int left,top;boolean moved;
            public boolean onTouch(View v,MotionEvent e){
                if(e.getAction()==MotionEvent.ACTION_DOWN){
                    x=e.getRawX();y=e.getRawY();left=pos.x;top=pos.y;moved=false;
                }else if(e.getAction()==MotionEvent.ACTION_MOVE){
                    int dx=(int)(e.getRawX()-x),dy=(int)(e.getRawY()-y);
                    if(Math.abs(dx)+Math.abs(dy)>dp(4))moved=true;
                    pos.x=Math.max(0,Math.min(width-panel.getWidth(),left+dx));
                    pos.y=Math.max(0,Math.min(height-panel.getHeight(),top+dy));
                    wm.updateViewLayout(panel,pos);
                }else if(e.getAction()==MotionEvent.ACTION_UP&&!moved){
                    buttons.setVisibility(buttons.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE);
                }
                return true;
            }
        });
        panel.addView(summary,new LinearLayout.LayoutParams(-1,-2));
        buttons=new LinearLayout(this);buttons.setOrientation(LinearLayout.VERTICAL);panel.addView(buttons);
        Button pause=button("정지",()->{});
        pause.setOnClickListener(v->{
            if(number==null||bar==null){hint("영역을 먼저 지정하세요.");return;}
            paused=!paused;count.rebase();activate();
        });
        row(button("영역",()->{regions=null;count.rebase();pick(false);}),pause,
            button("초기화",()->{count.reset();activate();}));
        row(button("−1",()->{count.finish();count.total=Math.max(0,count.total-1);render();}),
            button("+1",()->{count.finish();count.total++;render();}),button("종료",this::stopSelf));
        pauseButton=pause;
        pos=params(dp(184),-2);pos.x=Math.max(0,width-dp(194));pos.y=height/2;
        wm.addView(panel,pos);render();
    }
    private Button pauseButton;
    private void activate(){
        regions=number!=null&&bar!=null&&!paused?new Regions(number,bar):null;
        ui.removeCallbacks(frameWatch);
        lastFrame=SystemClock.elapsedRealtime();
        if(regions!=null)ui.postDelayed(frameWatch,300);
        pauseButton.setText(paused?"재개":"정지");render();
    }
    private String shown="";
    private void render(){
        String state=number==null||bar==null?"영역을 눌러 지정":paused?"판독 정지":count.status;
        String s="소모 "+count.total+"   ·   "+(count.current<0?"—":count.current+"/"+count.cap)+"\n"+state;
        if(!s.equals(shown)){shown=s;summary.setText(s);}
    }
    private Rect pendingNumber;
    private void pick(boolean second){
        panel.setVisibility(View.GONE);
        selector=new View(this){
            final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
            float x,y,u,v;
            boolean dragging;
            @Override protected void onDraw(Canvas c){
                c.drawColor(0x36000000);
                if(!dragging){
                    float cx=getWidth()/2f,cy=getHeight()/2f;
                    float half=Math.min(dp(172),cx-dp(12));
                    String task=second?"② 숫자 위 바 안쪽 전체 폭을 얇게 드래그":"① 현재/최대 체력 숫자 전체를 드래그";
                    paint.setStyle(Paint.Style.FILL);paint.setColor(0xf917191b);
                    c.drawRoundRect(cx-half,cy-dp(42),cx+half,cy+dp(42),dp(12),dp(12),paint);
                    paint.setTextAlign(Paint.Align.CENTER);
                    paint.setColor(0xffffe13a);paint.setTextSize(dp(15));
                    float fit=(2*half-dp(20))/paint.measureText(task);
                    if(fit<1)paint.setTextSize(paint.getTextSize()*Math.max(.5f,fit));
                    c.drawText(task,cx,cy-dp(5),paint);
                    paint.setColor(0xffe5e5e5);paint.setTextSize(dp(12));
                    c.drawText("짧게 탭하면 취소",cx,cy+dp(20),paint);
                    return;
                }
                paint.setColor(0xffffe13a);
                paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(dp(2));
                c.drawRect(Math.min(x,u),Math.min(y,v),Math.max(x,u),Math.max(y,v),paint);
            }
            @Override public boolean onTouchEvent(MotionEvent e){
                u=e.getX();v=e.getY();
                if(e.getAction()==MotionEvent.ACTION_DOWN){dragging=true;x=u;y=v;}
                invalidate();
                if(e.getAction()==MotionEvent.ACTION_UP||e.getAction()==MotionEvent.ACTION_CANCEL){
                    int[] at=new int[2];getLocationOnScreen(at);
                    Rect r=new Rect(Math.round(Math.min(x,u)),Math.round(Math.min(y,v)),
                        Math.round(Math.max(x,u)),Math.round(Math.max(y,v)));
                    r.offset(at[0],at[1]);
                    boolean ok=e.getAction()!=MotionEvent.ACTION_CANCEL&&r.width()>=24&&r.width()<=width
                        &&r.height()>=(second?3:9)&&r.height()<=height/5&&r.width()>(second?5:1)*r.height()
                        &&new Rect(0,0,width,height).contains(r);
                    wm.removeView(this);selector=null;
                    if(ok&&!second){pendingNumber=r;pick(true);}
                    else{
                        if(ok){number=pendingNumber;bar=r;paused=false;}
                        panel.setVisibility(View.VISIBLE);activate();
                    }
                }
                return true;
            }
        };
        wm.addView(selector,params(-1,-1));
    }
    @Override public void onDestroy(){
        stopped=true;regions=null;ui.removeCallbacks(frameWatch);
        if(running)state="화면 공유가 종료됐습니다.";
        running=false;
        if(selector!=null&&selector.isAttachedToWindow())wm.removeView(selector);
        if(panel!=null&&panel.isAttachedToWindow())wm.removeView(panel);
        if(mirror!=null)mirror.release();
        if(share!=null){share.unregisterCallback(callback);share.stop();}
        if(frames!=null)frames.close();
        if(worker!=null)worker.quitSafely();
        if(recognizer!=null)recognizer.close();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }
}
