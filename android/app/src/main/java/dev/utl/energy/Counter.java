package dev.utl.energy;

import java.util.regex.*;

/** Only validated, visible endpoints are counted. Timestamps are capture times in ms. */
final class Counter {
    private static final Pattern PAIR=Pattern.compile("([0-9]{1,3})/([0-9]{2,3})");
    int current=-1, cap=-1, total, spent, recovered;
    private int candidate=-1, denominator=-1, tiny=-1;
    private long first, latest, miniFirst, miniLast;
    String status="판독 대기";
    void rebase(){
        finish();current=cap=candidate=-1;status="기준 대기";
    }
    void reset(){ tiny=-1;total=spent=recovered=0;rebase(); }
    void finish(){
        if(tiny>=0) commit(tiny);
        tiny=-1;
    }
    private void commit(int n){
        int d=n-current;
        if(current>=0 && d<0){spent=-d;total+=spent;}
        if(current>=0 && d>0)recovered=d;
        current=n;
    }
    void expire(long now){
        if(tiny>=0 && (now-miniLast>150 || now-miniFirst>1200))finish();
    }
    void gap(String reason){
        candidate=-1;status=reason;
    }
    void sample(String digits,double ratio,long time){
        expire(time);
        Matcher m=PAIR.matcher(digits.replaceAll("\\s+",""));
        if(!m.matches()){gap("숫자 확인 중");return;}
        int n=Integer.parseInt(m.group(1)), max=Integer.parseInt(m.group(2));
        if(max<50||max>200||n>max||ratio<0||ratio>1||!Double.isFinite(ratio)
           ||Math.abs((double)n/max-ratio)>(n==0?.018:.055)){
            gap("바 불일치");return;
        }
        int last=tiny>=0?tiny:current;
        if(n==last&&max==cap){gap("추적 중");return;}
        if(candidate!=n||denominator!=max||time-latest>260||time<=latest){
            candidate=n;denominator=max;first=latest=time;status="확인 중";return;
        }
        latest=time;
        boolean extreme=n==0||max!=cap||(last>=0&&Math.abs(n-last)>=Math.min(40,max*.35));
        if(time-first<(extreme?180:50))return;
        candidate=-1;status="추적 중";
        if(max!=cap||last<0){finish();current=n;cap=max;return;}
        if(Math.abs(n-last)<=2){
            if(tiny<0)miniFirst=time;
            tiny=n;miniLast=time;return;
        }
        finish();commit(n);
    }
}
