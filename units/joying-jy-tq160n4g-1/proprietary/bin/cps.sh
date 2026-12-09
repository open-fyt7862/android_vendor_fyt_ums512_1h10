#!/system/bin/sh

a=0
b=30
while  test ! -h /data/data/com.syu.carlink/lib ; do
sleep 1
echo "wait lib for  CarplayService" $a
let a++

#if [ "$a" -ge "$b" ]
#then
#break;
#fi

done
 
echo "start CarplayService"

export LD_LIBRARY_PATH=/data/data/com.syu.carlink/lib:/data/data/com.syu.cpres/lib
if test -d /data/media/0/logcarplay  
then

logwrapper /system/bin/CarplayService 

else

/system/bin/CarplayService 

fi  
 


