package dev.utl.energy;

import android.app.Activity;
import android.graphics.*;
import android.os.*;
import android.content.*;
import android.provider.Settings;
import android.net.Uri;
import android.media.projection.*;
import android.widget.*;
import android.view.*;
import android.content.pm.PackageManager;

public final class MainActivity extends Activity {
    private Button start;
    private TextView info;
    private boolean awaitingShare;
    private boolean inFront;
    private static final String READY="화면 공유를 허용하면 추적 패널이 나타납니다.";
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Runnable refresh=new Runnable(){
        @Override public void run(){
            if(!inFront)return;
            info.setText(Capture.state);
            start.setEnabled(!Capture.running);
            start.setText(Capture.running?"패널 실행 중":Settings.canDrawOverlays(MainActivity.this)?"화면 공유 시작":"다른 앱 위에 표시 허용");
            ui.postDelayed(this,400);
        }
    };
    private int dp(int n){ return Math.round(n*getResources().getDisplayMetrics().density); }

    @Override protected void onCreate(Bundle b){
        super.onCreate(b);
        ScrollView page=new ScrollView(this);
        LinearLayout col=new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(24),dp(64),dp(24),dp(56));
        page.setBackgroundColor(0xff17191b);
        page.addView(col);
        label(col,"UTL   /   Android · 시험판 2",15,0xffffe13a);
        label(col,"체력 추적",28,0xffffffff);
        View sample=new View(this){
            final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
            final int[] values={80,60,70,50};
            int step;
            { setContentDescription("판독 연습");setOnClickListener(v->{step=(step+1)%values.length;invalidate();}); }
            @Override protected void onDraw(Canvas c){
                int n=values[step],w=getWidth();
                paint.setStyle(Paint.Style.FILL);
                paint.setColor(0xff777777);
                c.drawRect(0,0,w,dp(18),paint);
                paint.setColor(0xff19beee);
                c.drawRect(0,0,w*n/100f,dp(18),paint);
                c.drawColor(0x00000000);
                paint.setColor(Color.WHITE);
                c.drawRect(0,dp(18),w,dp(54),paint);
                paint.setTypeface(Typeface.DEFAULT_BOLD);paint.setTextAlign(Paint.Align.CENTER);
                paint.setTextSize(dp(24));paint.setColor(0xff784622);
                c.drawText(n+"/100",w/2f,dp(44),paint);
            }
        };
        col.addView(sample,new LinearLayout.LayoutParams(-1,dp(54)));
        label(col,"판독 연습  ·  위 바를 누르면 80 → 60 → 70 → 50으로 바뀝니다. 연습 후 초기화를 누르세요.",13,0xffb6bdc5);
        label(col,"전체 화면을 공유한 뒤 패널의 ‘영역’을 누르세요. 게임 또는 연습 화면에서 숫자 전체와 바 안쪽 전체 폭을 차례로 지정하세요.",15,0xffeeeeee);
        label(col,"다른 앱과 알림까지 공유 범위에 들어갑니다. 기기에서만 분석하고 저장·전송하지 않습니다. 정지는 판독만 멈춥니다. 공유를 끝내려면 종료를 누르세요.",14,0xffb6bdc5);
        info=new TextView(this);info.setTextColor(0xffffe13a);info.setTextSize(15);
        info.setPadding(0,0,0,dp(12));col.addView(info);
        start=new Button(this);
        start.setBackgroundColor(0xffffe13a); start.setTextColor(0xff17191b);
        start.setOnClickListener(v->begin());
        col.addView(start);
        Button stop=new Button(this);stop.setText("화면 공유 종료");
        stop.setOnClickListener(v->stopService(new Intent(this,Capture.class)));
        col.addView(stop);
        setContentView(page);
    }

    private void label(LinearLayout col,String s,int size,int color){
        TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);
        t.setPadding(0,0,0,dp(20));t.setLineSpacing(0,1.18f);col.addView(t);
    }
    @Override protected void onResume(){
        super.onResume();
        inFront=true;
        if(!Settings.canDrawOverlays(this)) Capture.state="설정에서 UTL 체력 추적의 ‘다른 앱 위에 표시’를 허용하세요.";
        else if(Capture.state.startsWith("설정에서"))Capture.state=READY;
        refresh.run();
        if(awaitingShare)ui.post(this::requestShare);
    }
    @Override protected void onPause(){
        inFront=false;
        ui.removeCallbacks(refresh);
        super.onPause();
    }
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] grants){
        super.onRequestPermissionsResult(code,permissions,grants);
        if(code==7){
            awaitingShare=true;
            if(inFront)ui.post(this::requestShare);
        }
    }
    private void begin(){
        if(!Settings.canDrawOverlays(this)){
            try{
                startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,Uri.parse("package:"+getPackageName())));
            }catch(ActivityNotFoundException e){
                startActivity(new Intent(Settings.ACTION_SETTINGS));
            }
            return;
        }
        if(Build.VERSION.SDK_INT>=33 && checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=PackageManager.PERMISSION_GRANTED
            && !getPreferences(0).getBoolean("notified",false)){
            getPreferences(0).edit().putBoolean("notified",true).apply();
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},7);
            return;
        }
        awaitingShare=true;
        requestShare();
    }
    private void requestShare(){
        if(!inFront||!awaitingShare||Capture.running)return;
        awaitingShare=false;
        if(!Settings.canDrawOverlays(this)){Capture.state="다른 앱 위에 표시 권한을 확인하세요.";return;}
        try{
        MediaProjectionManager pm=getSystemService(MediaProjectionManager.class);
        Intent permission=Build.VERSION.SDK_INT>=34
            ?pm.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
            :pm.createScreenCaptureIntent();
        startActivityForResult(permission,9);
        }catch(RuntimeException error){
            Capture.state="화면 공유 요청 실패 · "+error.getClass().getSimpleName();
        }
    }
    @Override protected void onActivityResult(int req,int result,Intent data){
        super.onActivityResult(req,result,data);
        if(req==9 && result==RESULT_OK && data!=null){
            try{
                Capture.state="화면 공유 준비 중";
                startForegroundService(new Intent(this,Capture.class).putExtra("grant",data));
            }catch(RuntimeException e){
                Capture.state="서비스 시작 실패 · "+e.getClass().getSimpleName();
            }
        }else if(req==9){Capture.state="화면 공유가 취소됐습니다. 시작을 다시 눌러 주세요.";}
    }
}
