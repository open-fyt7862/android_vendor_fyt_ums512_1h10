#!/system/bin/sh

echo '1'>/sys/bus/platform/drivers/usb20_otg/force_usb_mode

stop adbd
