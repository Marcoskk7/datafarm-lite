# CaP online HDF5 export16 独立有界核对

**状态：complete_bounded_alignment_pass**

只读原始数据；未重复launch、API、physics、测试；未读Judge/private/Holdout。速度合规暂缓，视觉质量不作为本次门槛。

## 核对范围
```json
{
  "numeric_streams": "all state/action/contact/event rows",
  "frames": "all mapping/time/extrinsics/embedded provenance rows",
  "rgb": "six slices: initial/midpoint/fresh terminal for each of two cameras",
  "external_receipts": "six sampled frame/callback receipts plus close receipt",
  "excluded": [
    "API",
    "physics",
    "Judge/private/Holdout",
    "speed compliance",
    "visual-quality certification"
  ]
}
```

## 实际结果
- **pass** SEALED_EPISODE_SCENE_RUNTIME_EXPERT_CAPTURE_HASH_BINDING {"states": 4924, "actions": 4923, "terminal_origin": "recorded"}
- **pass** CURRENT_RESOLVED_MODULE_SOURCE_HASHES {"modules": 12}
- **pass** ALL_CAPTURE_FRAME_INVOCATION_HOST_TIMES_AND_SOURCE_MAPPINGS {"frames": 2464, "invocations": 4925, "callbacks": 1232}
- **pass** CLOSED_FLUSH_RECEIPT_AND_FRESH_TERMINAL_INVOCATION {}
- **pass** ALL_HDF5_STATE_ACTION_CONTACT_EVENT_DATASETS_EXACT {"datasets": 24, "states": 4924, "actions": 4923}
- **pass** ALL_TWO_VIEW_HDF5_FRAME_MAPPING_HOST_TIMESTAMPS_EXTRINSICS {"frames": 2464, "cameras": 2}
- **pass** SIX_SOURCE_PNG_RGB_PIXEL_AND_CALLBACK_RECEIPT_SAMPLES {"samples": 6}
- **pass** FULL_HDF5_STREAMED_SHA256 {"bytes": 2175063656}

## Blocker / 未验证
```json
{
  "blockers": [],
  "unverified": [
    "All RGB pixels outside six sampled slices not compared.",
    "All external PNG/callback/frame-receipt inventory files not rehashed; six frames and close receipt verified.",
    "Task success, CaP generation attribution, visual quality, calibration pixel accuracy, dataset admission and speed compliance outside this review."
  ]
}
```

完整source refs、frame samples、SHA-256、完成条件与时间范围见同名JSON。只标仿真合成数据，不认证task success、sim2real、视觉质量或dataset admission。

## 历史源码绑定增补

- ledger launch commit **ae01e5b9f8152670ae940c21471fa7d6de923746**，dirty_paths=0；直接核对历史 Git blob 字节，不以当前 WIP 为准。
- capture source pins **12/12** 与历史源码一致；历史 exporter及helpers/tests哈希补录JSON。
- Lorentz当前exporter/tests内存优化WIP不用于重绑定、不当成历史mismatch。
- 生产完成554.66s，ledger child exit0于09:40:16Z；独立QC用时21.93s。
- 全量：**4924 states / 4923 actions、24个state/action/contact/event数据集；2464帧mapping/time/hosttime/extrinsics**。两视图各1232帧。
- RGB仅**六张**（两视图×initial/midpoint/terminal），逐像素对照PNG通过；7396个外部inventory文件未全量复哈希。
- terminal step4923,time41.025s；前一periodic step4920，fresh terminal保持独立callback。非同step重复生产样例。
- HDF5全文件流式SHA-256通过：`b046a5a51604ea6c887e905451f9dd0887ed433294b9cf0f7bc1000ef9cdebb9`；2175063656bytes。
