# 在线相机、HDF5与对齐验收

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

## 在线链路通过，视觉质量未认证
Native MuJoCo3.12.0/EGL，同 advancing MjData callback，非offline restore/replay、非Isaac RTX。head静止/wrist跟随left_end_link；全3134frame transform独立复算误差≤7.77e-16（代数一致不是像素标定）。每4controlticks采样，加独立fresh terminal及closeflush。

- manual12：6262actions/6263states，1567frames/view，共3134PNG。HDF5 manual-online-canary-12.h5，2761122648bytes，SHA a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39。
- CaP18109：4923actions/4924states，1232frames/view，共2464PNG；cap-dev18109-online-16.h5，SHA b046a5a51604ea6c887e905451f9dd0887ed433294b9cf0f7bc1000ef9cdebb9。export16 childexit0，新child仅重导同sealedEpisode，11 partial保留。其余两条capture已保存，不伪造已全部HDF5输出。

## 对齐证据
manual独立HDF522条state/action逐值、全frame/callback/hosttime/terminal/close核对PASS限定范围；另一独立审核逐像素对比3134RGB全部一致。语义keyframes388/2688/5332（head+wrist）分别抓取前/抬起后/松爪后，索引与源事件绑定已保存。

初审state time FAIL是 arange/120 vs源 arange*(1/120)公式不一致，max7.1054e-15s；独立真实h5py按源公式完全匹配。保留raw_final_audit_errors和诊断，不改数据。

## 未验证
视觉工具此上下文返回编码载荷，不能声称亲眼判读；腕部近场遮挡曾被另一reviewer记录但当前视觉/像素标定仍未认证。独立manual全9406-file再复哈希150s超时保留，不能称该额外检查全PASS。depth未启用，dataset_admission未认证。CaP独立HDF5 QC仍以实际最终report为准。

证据：native-online-hdf5-independent-review-12.json/md、manual-online-image-alignment-review-12.json/md、cap-online-hdf5-independent-review-16（完成时）、capture manifest及完成回执。

## CaP export16 独立审核完成

`cap-online-hdf5-independent-review-16.json/md`：complete_bounded_alignment_pass，blockers0。全部4924states/4923actions、24条state/action/contact/event数据集逐值一致；全部2464frames mapping/time/hosttime/extrinsics一致；两相机各1232frames；六张initial/mid/terminal原PNG逐像素一致。2175063656bytes文件流式SHA通过。其余RGB与7396外部inventory未全量复核；不冒充全部RGB/视觉校准/admission通过。
