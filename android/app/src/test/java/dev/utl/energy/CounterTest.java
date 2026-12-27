package dev.utl.energy;
import org.junit.Test;
import static org.junit.Assert.*;

public class CounterTest {
    Counter c=new Counter();
    long clock=2000;
    void read(int n){
        c.sample(n+"/108",n/108.0,clock);
        c.sample(n+"/108",n/108.0,clock+(c.cap<0?200:50));
        clock+=clock==2000?300:90;
    }
    @Test public void rapidTraining(){
        read(71);read(56);read(44);assertEquals(27,c.total);
        assertEquals(12,c.spent);assertEquals(44,c.current);
    }
    @Test public void smooth(){
        for(int n:new int[]{60,58,59,57,58,56,57,67,47})read(n);
        assertEquals(23,c.total);assertEquals(10,c.recovered);
    }
    @Test public void recovery(){
        read(83);read(103);read(81);assertEquals(22,c.total);assertEquals(20,c.recovered);
        c.reset();assertEquals(0,c.total);assertEquals(-1,c.current);
    }
    @Test public void invalid(){
        read(80);c.sample("0/108",.74,clock);c.sample("0/108",.74,clock+220);
        c.sample("8/1",.74,clock+260);
        assertEquals(80,c.current);assertEquals(0,c.total);
    }
}
