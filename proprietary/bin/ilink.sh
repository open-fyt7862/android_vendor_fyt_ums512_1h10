#!/system/bin/sh

a=0
b=30
while  test ! -h /data/data/com.syu.carlink/lib ; do
sleep 1
echo "wait lib for  lmdnsd" $a
let a++

#if [ "$a" -ge "$b" ]
#then
#break;
#fi

done

export LD_LIBRARY_PATH=/data/data/com.syu.carlink/lib:/data/data/com.syu.cpres/lib
/system/bin/lmdnsd 


