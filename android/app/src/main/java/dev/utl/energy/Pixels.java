package dev.utl.energy;

import android.graphics.*;
import android.media.Image;
import java.nio.ByteBuffer;

final class Pixels {
    // Read the two selected regions only. Do not copy the full display to a bitmap.
    static Bitmap crop(Image frame,Rect region){
        if(!frame.getCropRect().contains(region))return null;
        Image.Plane plane=frame.getPlanes()[0];
        ByteBuffer data=plane.getBuffer();
        int step=plane.getPixelStride(),stride=plane.getRowStride(),w=region.width(),h=region.height();
        int[] colors=new int[w*h];
        for(int y=0;y<h;y++){
            int pos=(y+region.top)*stride+region.left*step;
            for(int x=0;x<w;x++,pos+=step){
                colors[y*w+x]=Color.rgb(data.get(pos)&255,data.get(pos+1)&255,data.get(pos+2)&255);
            }
        }
        return Bitmap.createBitmap(colors,w,h,Bitmap.Config.ARGB_8888);
    }
    static boolean actual(Bitmap b){
        int w=b.getWidth(),h=b.getHeight(),brown=0,blue=0,orange=0,white=0,count=0;
        for(int y=h/4;y<h*4/5;y++)for(int x=w/10;x<w*2/5;x++){
            int p=b.getPixel(x,y),r=Color.red(p),g=Color.green(p),v=Color.blue(p);
            count++;
            if(r>215&&g>215&&v>215)white++;
            else if(r>=62&&r<204&&r-g>10&&r-g<84&&g-v>3&&g-v<78&&r-v>=22)brown++;
            else if(v>155&&v-r>54&&g-r>15&&v-g>13)blue++;
            else if(r>=214&&r-g>38&&g-v>26)orange++;
        }
        return white>.08*count && brown>.05*count && brown>.85*Math.max(blue,orange);
    }
    static double fraction(Bitmap b){
        int colored=0,empty=0,bad=0,trail=0;
        for(int x=0;x<b.getWidth();x++){
            int yes=0,no=0;
            for(int y=0;y<b.getHeight();y++){
                int p=b.getPixel(x,y),r=Color.red(p),g=Color.green(p),v=Color.blue(p);
                int high=Math.max(r,Math.max(g,v)),low=Math.min(r,Math.min(g,v));
                if(high-low>50&&high>135)yes++;
                if(high-low<35&&high>54&&high<204)no++;
            }
            if(yes>b.getHeight()/2){colored++;if(empty>b.getWidth()*.06)trail++;}
            else if(no>b.getHeight()/2)empty++;
            else bad++;
        }
        if(bad>b.getWidth()*.15||trail>b.getWidth()*.05)return -1;
        return (double)colored/(colored+empty);
    }
}
