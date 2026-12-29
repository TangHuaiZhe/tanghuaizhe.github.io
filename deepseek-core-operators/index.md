---
layout: default
title: DeepSeek 的核心算子：从模型计算到 GPU Kernel
description: 用工程视角解释深度学习算子（Operator）、GPU Kernel、算子融合，以及 DeepSeek-V3 中 MLA、MoE 和推理性能的关系。
---

[返回个人知识站](/)

# DeepSeek 的核心算子：从模型计算到 GPU Kernel

> 整理日期：2026-12-29。本文以公开的 DeepSeek-V3 技术报告为主要架构案例。不同 DeepSeek 模型版本的具体实现可能不同，不能把 V3 的实现细节直接套用到所有版本。

## 一、先给出定义：算子究竟是什么？

**算子（Operator）是深度学习框架用来描述和执行一项张量计算的基本计算单元。**

例如，两个矩阵相乘：`C = A × B`。矩阵乘法（Matrix Multiplication）就是一个算子。其他常见算子包括加法、Softmax、归一化、矩阵转置、注意力计算和 Top-K 选择等。

在工程语境中，算子的含义比“一个数学公式”更具体：它通常是计算图或深度学习运行时能够识别、调度和组合的计算节点，具有输入、输出、数据类型、张量形状、设备实现等约定。

因此，算子不是一块实体硬件，也不一定对应一段独立的 GPU 程序。

### 一个直观例子

假设神经网络中的一层计算是：`Y = Softmax(X × W)`。框架可能把它表示为两个连续的计算节点：

1. **MatMul（矩阵乘法）**：计算 `X × W`。
2. **Softmax**：把结果转换成归一化的权重。

这两个节点就是两个算子。实际执行时，框架会根据输入张量的形状、数据类型和所在设备，选择合适的底层实现。

## 二、Operator、Kernel、Algorithm 有什么区别？

这是理解 AI 算力软件栈最重要的概念区分之一。

| 概念 | 中文 | 它回答的问题 | 示例 |
|---|---|---|---|
| Algorithm | 算法 | 用什么数学方法解决问题？ | Transformer Attention、反向传播 |
| Operator（Op） | 算子 | 计算图中有哪些计算节点？ | MatMul、Softmax、RMSNorm |
| Kernel | 计算内核 | 某项计算在硬件上由什么程序执行？ | CUDA Kernel、Triton Kernel |
| Compiler | 编译器 | 如何把计算表达转换成目标硬件可执行的代码？ | 图优化、算子融合、代码生成 |

**一个算子可以有多个 Kernel 实现。**例如，同一个矩阵乘法算子，可能根据 CPU/GPU、数据类型、矩阵尺寸和硬件架构，选择不同实现。

反过来，**多个算子也可能被融合成一个 Kernel**。例如把矩阵乘法后面的偏置相加和激活函数融合执行，减少中间结果写回显存的次数。

PyTorch 对 Operator 和 Kernel 的区分也体现了这一点：Operator 负责接入运行时和相关子系统，一个 Operator 可以关联不同设备上的 Kernel。详见文末 PyTorch 的官方说明。

## 三、从模型到 GPU：一层层发生了什么？

可以把执行过程理解为这条链路：

`模型结构 → 计算图（Graph）→ 算子（Operators）→ 编译与调度 → Kernel → GPU 执行`

| 层次 | 主要职责 |
|---|---|
| 模型结构 | 定义网络由哪些模块组成，以及数据如何流动 |
| 计算图 | 把计算拆成可分析、可优化的节点和依赖关系 |
| 算子 | 描述每个节点的计算语义和输入输出 |
| 编译与调度 | 选择实现、融合计算、安排数据布局和执行顺序 |
| Kernel | 具体完成某一段硬件计算 |
| GPU | 使用计算单元、寄存器、片上缓存和显存真正执行 |

例如，模型需要执行一次 Attention。模型层面只需要表达“做注意力计算”；框架和编译器会把它进一步拆解或转换为矩阵乘法、缩放、掩码、Softmax、加权求和等计算，再选择对应 Kernel。优化后，这些步骤也可能部分融合。

因此，研究一个 AI 芯片，不能只看它的理论 FLOPS，还要看从算子到 Kernel 的实现能否充分利用芯片。

## 四、大模型最常见的核心算子

| 算子 | 英文 / 常见名称 | 主要作用 |
|---|---|---|
| 矩阵乘法 | GEMM / MatMul | 执行线性层、注意力投影和专家网络中的大量乘加计算 |
| 归一化 | RMSNorm / LayerNorm | 稳定网络中的数值分布 |
| 位置编码 | RoPE | 将位置信息注入 Query 和 Key |
| 注意力 | Attention / SDPA | 计算不同 Token 之间的关联并聚合信息 |
| 激活函数 | SiLU / SwiGLU | 提供非线性变换 |
| 路由 | Router / Top-K | 在 MoE 模型中决定 Token 交给哪些专家 |
| 数据分发 | Dispatch / All-to-All | 把 Token 发送到对应专家所在的设备 |
| 结果合并 | Combine / Gather | 收集专家输出并合并结果 |
| 量化与反量化 | Quantize / Dequantize | 在不同数值精度间转换，节省存储和计算成本 |

这些算子的重要性并不相同。矩阵乘法通常占据大量计算工作；Attention 对显存访问和序列长度非常敏感；MoE 的 Dispatch/Combine 则可能受到跨 GPU 通信、数据重排和负载不均衡的限制。

## 五、DeepSeek-V3 中值得重点关注的计算模块

DeepSeek-V3 技术报告披露：模型总参数量为 671B，每个 Token 激活的参数量约为 37B。它采用了 **MLA（Multi-head Latent Attention，多头潜在注意力）** 和 **DeepSeekMoE（混合专家架构）**。

要注意：MLA 和 DeepSeekMoE 首先是模型架构或计算模块，不是某一个单独的底层算子。它们由一组算子、数据搬运和 Kernel 共同实现。

### 1. MLA：多头潜在注意力

传统多头注意力（MHA）需要为每层、每个 Token 保存 Key 和 Value。上下文越长，KV Cache（键值缓存）通常越大。

MLA 的核心思路是：**把 Key/Value 相关信息压缩到一个低维潜在表示中，在需要时再进行相应计算。**

这会影响一系列底层操作：

- 低秩投影（Linear Projection）。
- 潜在向量的压缩与恢复。
- RoPE 位置编码。
- 注意力分数计算。
- Softmax 与 Value 聚合。
- KV Cache 的读写和布局。

MLA 的价值不能简单归结为“少做了几次矩阵乘法”。它改变了注意力计算和 KV Cache 的数据表示方式，使模型在长上下文推理时有机会降低缓存占用和访存压力。

### 2. MoE：混合专家网络

MoE（Mixture of Experts）并不是让每一个 Token 都经过模型里的所有专家，而是由路由机制选择部分专家参与计算。

一个简化的 MoE 执行过程：

`Token → Router → Top-K → Dispatch → Expert FFN → Combine`

| 步骤 | 典型计算 / 操作 | 需要关注什么 |
|---|---|---|
| Router | 线性投影、路由打分 | 路由计算开销 |
| Top-K | 选择分数最高的专家 | 选择开销和负载分布 |
| Dispatch | Token 重排、跨设备发送 | All-to-All 通信、数据搬运 |
| Expert FFN | GEMM、激活函数、GEMM | 矩阵计算效率 |
| Combine | 收集结果、加权合并 | 通信、同步和结果重排 |

MoE 的性能瓶颈不一定在专家网络的矩阵乘法上。假设某一张 GPU 的专家计算很快，但 Token 分布不均衡，部分 GPU 需要等待其他 GPU 的数据，整体吞吐量仍然会下降。

所以，**MoE 优化不仅是算得快，还要分得合理、传得及时、各个专家负载均衡。**

### 3. GEMM：矩阵乘法

矩阵乘法是 Transformer 中最核心的基础计算之一。线性投影、注意力中的 Q/K/V 变换、MLP/FFN、MoE 专家网络都大量使用矩阵乘法。

对 GPU 来说，GEMM 性能会受到多方面影响：数据类型与精度（例如 FP16、BF16、FP8）；矩阵形状是否适合硬件计算单元；数据布局与内存访问是否连续；分块（Tiling）和缓存复用是否充分；Kernel 调度和融合是否减少了额外开销。

这也是为什么芯片厂商不能只展示一个理论峰值算力，还需要证明实际模型中的 GEMM 能达到怎样的性能。

### 4. RMSNorm、RoPE 与激活函数

这些计算单元的数学规模可能不如大矩阵乘法，但它们位于模型执行路径上，调用次数多，而且常常受显存访问与 Kernel 启动开销影响。

- **RMSNorm**：对向量进行均方根归一化，通常需要读取数据、计算平方均值、归一化并缩放。
- **RoPE**：对 Query 和 Key 的部分维度执行旋转变换，引入位置信息。
- **SiLU / SwiGLU**：执行非线性激活和门控计算。

对于这些算子，减少中间张量、合并读写和降低 Kernel 启动次数，可能比单纯增加计算单元更重要。

## 六、为什么算子优化能显著提升推理速度？

GPU 并不是只要有数据就能立刻满负荷计算。执行一个算子时，可能遇到三类瓶颈：

### 1. 计算瓶颈（Compute-bound）

GPU 的计算单元已经接近满负荷，计算本身耗时最多。典型例子是足够大的矩阵乘法。

优化方向：更高效的 GEMM Kernel、合适的数据精度、矩阵分块，以及利用硬件矩阵计算单元。

### 2. 显存带宽瓶颈（Memory-bound）

计算量不大，但需要从显存读取或写入大量数据。GPU 计算单元可能在等待数据。

典型例子：部分归一化、逐元素变换，以及较长上下文下的 KV Cache 访问。

优化方向：减少中间张量、提高数据复用、改善访存连续性、使用算子融合。

### 3. 通信瓶颈（Communication-bound）

计算分布在多张 GPU 上，需要交换数据。GPU 算得快，并不代表 GPU 之间传得快。

典型例子：MoE 的跨设备 Token Dispatch/Combine。

优化方向：减少通信量、改善负载均衡，并尽量让通信和计算重叠执行。

### 一个经典案例：FlashAttention

标准 Attention 可以拆成：

`QKᵀ → Scale / Mask → Softmax → ×V`

如果每个步骤都把中间结果写入显存、再由下一个步骤重新读取，就会产生大量内存访问。

FlashAttention 的核心是 IO-aware（关注数据输入输出）的算法设计：通过分块处理和在线 Softmax 等方法，减少高带宽显存（HBM）与片上 SRAM 之间的数据读写，并把多个 Attention 计算步骤融合到 GPU Kernel 中。

这里有一个重要区分：

- Attention 是模型中的计算模块。
- FlashAttention 是优化 Attention 的算法和实现方式。
- FlashAttention Kernel 是在 GPU 上运行的具体程序。

它们不是同一个概念。

## 七、算子融合（Operator Fusion）是什么？

假设模型先进行矩阵乘法，再执行偏置相加，最后进行激活：

`Y = SiLU(XW + b)`

一种直接实现方式是：

1. 执行 MatMul，将结果写入显存。
2. 读取结果，执行 Add，将结果再次写入显存。
3. 再读取结果，执行 SiLU 并写回。

如果这三个步骤可以融合成一个 Kernel，就可能在计算过程中直接复用中间结果，减少显存读写和 Kernel 启动次数。

但融合并不是越多越好。过度融合可能增加寄存器占用、降低并行度，甚至让 Kernel 性能变差。最终要根据张量形状、硬件资源和实际负载测量。

## 八、评估国产 AI 芯片：不要只看理论算力

理解算子之后，再看 AI 芯片，就可以建立一个更完整的判断框架。

| 维度 | 要问的问题 |
|---|---|
| 算子覆盖率 | 常见算子以及模型特有算子是否都有可用实现？ |
| Kernel 性能 | GEMM、Attention、RMSNorm、MoE 等实际表现如何？ |
| 编译器 | 能否自动选择实现、融合算子并生成高效代码？ |
| 精度支持 | FP16、BF16、FP8 等格式是否完整、高效且数值稳定？ |
| 通信能力 | 多卡 All-to-All 和集合通信效率如何？ |
| 模型适配 | DeepSeek 等真实模型是否能够稳定运行？是否需要大量修改？ |
| 端到端性能 | 实际吞吐量、延迟、显存占用和每 Token 成本是多少？ |

还要区分训练和推理：

- **训练（Training）**：计算前向传播、反向传播和参数更新，通常涉及大规模矩阵运算、梯度和跨卡通信。
- **推理（Inference）**：输入提示词并逐 Token 生成结果。除了计算速度，还要关注 KV Cache、首 Token 延迟和逐 Token 延迟。

推荐关注以下指标：

- **TTFT（Time to First Token）**：从请求发出到第一个 Token 返回的时间。
- **TPOT（Time per Output Token）**：生成后续每个 Token 的平均耗时。
- **Throughput**：单位时间内处理的 Token 数量。
- **Cost per Token**：生成单位数量 Token 的实际成本。
- **Memory Usage**：模型权重、KV Cache 和中间数据的显存占用。

一个芯片即使有很高的理论 FLOPS，如果 Attention、MoE 通信或编译器优化较弱，最终端到端性能仍可能不理想。

## 九、总结：真正要理解的是软硬件协同

可以把这件事压缩成四句话：

1. **算子（Operator）描述模型要做什么计算。**
2. **Kernel 决定这些计算如何在硬件上具体执行。**
3. **编译器负责选择、融合和调度算子与 Kernel。**
4. **硬件能力、软件栈和模型结构共同决定最终性能。**

DeepSeek 的工程价值不只是模型结构设计，也包括如何让 MLA、MoE、矩阵乘法、数据搬运和多卡通信在真实硬件上高效协同。

从 AI 基础设施（AI Infra）的角度看，算子是连接模型算法和芯片硬件的关键层。理解了算子，才能进一步理解为什么两款理论算力接近的 GPU，运行同一个大模型时，实际速度和成本可能差异很大。

## 参考资料

1. [DeepSeek-V3 Technical Report（技术报告）](https://arxiv.org/abs/2412.19437)：MLA、DeepSeekMoE、FP8 训练框架和系统设计。
2. [DeepSeek-V3 官方代码仓库](https://github.com/deepseek-ai/DeepSeek-V3)：公开模型实现与运行说明。
3. [PyTorch：Tensor and Operator Basics](https://github.com/pytorch/pytorch/wiki/Tensor-and-Operator-Basics)：解释 Tensor、Operator 和 Kernel 的区别。
4. [PyTorch ATen 文档](https://docs.pytorch.org/cppdocs/api/aten/index.html)：张量及数学操作库。
5. [FlashAttention 论文](https://arxiv.org/abs/2205.14135)：IO-aware Attention 算法与显存访问优化。
