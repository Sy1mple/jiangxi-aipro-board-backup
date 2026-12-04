# 江西 AIpro 平台备份与部署

私有仓库。平台默认45门课程、214个代码单元验收通过。

## 新板部署

要求同型号 OrangePi AIpro Ascend310B1、Ubuntu22.04 ARM64、匹配 CANN8.0.0、驱动25.2.0。部署脚本先检查系统，再处理NVMe。新空白盘自动建立ext4与/data开机挂载；已存在单一ext4分区只挂载。系统盘、多个NVMe、未知签名或分区会停止，绝不强制擦除已有数据。已有平台拒绝覆盖。

先克隆本私有仓库。用有本仓库只读权限的GitHub令牌授权Release下载（不要把令牌写进脚本、仓库或Shell历史）：

```bash
read -rsp 'GitHub token: ' GITHUB_TOKEN; echo
export GITHUB_TOKEN
sudo --preserve-env=GITHUB_TOKEN python3 deploy.py
unset GITHUB_TOKEN
```

部署过程下载deploy-20261204 Release、逐分卷校验SHA256、还原完整离线安装包并安装，最后测试NPU和HTTPS。部署完成访问 https://目标板IP/；管理员HwHiAiUser，密码为该板系统密码。

**上传完成前 deploy-20261204 Release 为草稿，部署入口暂不可用。** 第二台物理板尚未执行端到端安装；当前板已验证/data检查、安装防覆盖、45门默认课程与多用户流程。

## 整板备份

board-20261204 Release存放加密的系统文件、/data和/exchange分卷。运行中备份不包含内存或虚拟内核文件系统；备份输出本身排除以避免递归。manifest.json记录每卷大小、SHA256以及tar警告。它不是原始磁盘镜像，不能直接dd刷写。

恢复私钥单独离线保存在操作者电脑，不上传此仓库。私钥丢失无法解密。恢复时按manifest顺序拼接各组分卷后，用OpenSSL CMS解密，再经zstd解压tar；先在空目录检查，避免直接覆盖运行系统。

```bash
cat system.cms.part-* | openssl cms -decrypt -binary -inform DER -inkey recovery-key.pem | zstd -d | tar -tf -
```

**全部上传和回读校验完成前，不能认定GitHub备份完整。**

## 验收范围

视频和音频流使用内置合成输入；实体摄像头、麦克风与RTSP尚未验收。platform目录是可审阅源码，运行环境和模型见Release。源板学生账号及密钥只在加密备份中，未放入明文Git源码。

Windows 恢复请使用 OpenSSL 的 `-binary -out archive.tar.zst` 写入文件，再解压；避免通过文本模式管道传输二进制。
