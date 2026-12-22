#!/bin/bash
# 漫剧工作流：开机自动调用 /root/deploy/boot_repair.sh（平台 start.d 钩子）
/root/deploy/boot_repair.sh >>/root/deploy/logs/boot_repair.log 2>&1
