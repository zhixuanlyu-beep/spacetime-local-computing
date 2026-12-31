# M68 补测　为何差值会趋于常数

[主结果](M68.md) · [补测登记](../experiments/m68_current.json) · [解析式和独立路径计算](../stlocal/current_formulas.py) · [检查程序](../stlocal/current_trial.py) · [摘要](../benchmarks/M68-current.json) · [逐个宽度的记录](../benchmarks/M68-current.json.gz)

主实验[事前登记](../experiments/m68.json)给出了极限与有限误差的预测。[保存主实验](https://github.com/zhixuanlyu-beep/spacetime-local-computing/commit/9ac7c5d)之后，又登记了以下逐圈系数、路径和、有限宽度极限及 11 个额外宽度。这里只讨论单标记、$\delta=1$、无观察记忆、额外位置钟从零出发的情况。钟本身不被中途投影。

## 一、把两个极限变成一个方向投影

令 $Y=n-2x$。每一步当物质位是 0，$Y$ 加一，是 1 则减一。另一只旧钟的共同相位和 $i^{-kx}$ 都不影响无绕回指针的位置概率或粒子约化态，所以这一节令 $k=0$。用 $e^{ipY}$ 作傅里叶约定，取 $p$ 在 $[0,2\pi)$ 上均匀分布，平均写作 $\langle\cdot\rangle_p$。单步为

$$
U(p)=H\exp(ip Z)
=\frac{i\sin p\,I+\cos p\,X+\sin p\,Y_{\rm P}+\cos p\,Z}{\sqrt2},
$$

其中 $X,Y_{\rm P},Z$ 是 Pauli 算子。定义

$$
K_n=-iU^{-n}\partial_p U^n
=\sum_{d=0}^{n-1}U^{-d}ZU^d .
$$

指针从原点出发，初始自旋向量 $\chi=(1,i^j)^T/\sqrt2$ 与 $p$ 无关。由 Parseval 恒等式，$\mathbb E Y=\langle\chi^\dagger K_n\chi\rangle_p$，$\mathbb E Y^2=\langle\|K_n\chi\|^2\rangle_p$。第二式是先求一阶导数的模平方，包含位置的全部二阶矩。

令 $q=\cos^2 p$。共轭作用在三维实向量上是绕

$$
v=(\cos p,\sin p,\cos p)/\sqrt{1+q}
$$

旋转，转角 $\theta$ 满足 $\cos\theta=-q$。把 Z 的单位方向 $e_z$ 分成沿轴和平行于垂直面的两项。每次相加时沿轴部分不变，垂直分量旋转。垂直分量的和 $R_n$ 长度至多

$$
2/|1-e^{i\theta}|=\sqrt{2/(1+q)}\le\sqrt2 .
$$

于是 $K_n$ 的向量为 $n v_z v+R_n$，且 $R_n\perp v$。初态的 Bloch 向量为 $(\cos(j\pi/2),\sin(j\pi/2),0)$。对 $p$ 平均，$v_zv_y$ 是奇函数，而

$$
\langle v_zv_x\rangle_p=\langle v_z^2\rangle_p
=\left\langle\frac q{1+q}\right\rangle_p
=1-\frac1{\sqrt2}=A .
$$

最后的积分可在四分之一周期用 $\tan p$ 换元。对任意实三向量 $v'$，$(v'\cdot\sigma)^2=\|v'\|^2I$。所以二阶矩中交叉项严格为零，有

$$
|\mathbb E Y-n A\cos(j\pi/2)|\le\sqrt2,\qquad
0\le\mathbb E Y^2-n^2 A\le2.
$$

这就是主实验的两条界。误差与非零方差同时成立。它们只限制一个终点位置分布的矩，没有给不同圈数之间指定一条实际经过所有位置的经典历史。

## 二、逐圈复核，避免只看渐近线

令 $T_d$ 为第一类 Chebyshev 多项式，$c_d$ 为旋转 $d$ 次后 Z 方向与自身的平均内积。沿轴权重为 $q/(1+q)$，其余项乘旋转余弦，因而

$$
c_d=\left\langle\frac{q+T_d(-q)}{1+q}\right\rangle_p .
$$

利用 $\sum_{d\ge0}T_d(-q)t^d=(1+qt)/(1+2qt+t^2)$ 以及

$$
\left\langle(1+2qt+t^2)^{-1}\right\rangle_p
=\frac1{(1+t)\sqrt{1+t^2}}\quad (|t|<1),
$$

得到两个生成函数

$$
C(t)=\sum_{d\ge0}c_dt^d=\frac{1-t/\sqrt{1+t^2}}{1-t},\qquad
T(t)=\sum_{d\ge0}\langle T_d(-q)\rangle_p t^d
=\tfrac12+\frac{1-t}{2\sqrt{1+t^2}} .
$$

令 $s=\cos(j\pi/2)$、$h=\sin(j\pi/2)$、$\tau_n=[t^n]T(t)$。因为 $UZU^\dagger=X$，X 初态的 Z 分量多旋转了一步。积分中交叉的 Y 分量为零，X 与 Z 对角项相等。旋转矩阵的迹为 $1+2\cos(n\theta)$。综上第 $n$ 次混合后的粒子有

$$
\langle X\rangle_n=s c_n,\quad
\langle Y_{\rm P}\rangle_n=h(1+2\tau_n-2c_n),\quad
\langle Z\rangle_n=s c_{n+1}.
$$

将第 0 至 $n-1$ 次的期望相加便得到一阶矩。将 $K_n$ 平方时，两个旋转方向的反对易子是内积的两倍乘 I，故

$$
\mathbb E Y_n=s\sum_{d=1}^n c_d,\qquad
\mathbb E Y_n^2=n+2\sum_{d=1}^{n-1}(n-d)c_d .
$$

这些量只需 $[t^{2l}]\,(1+t^2)^{-1/2}=(-1)^l\binom{2l}l/4^l$。对四种相位的 4,096 个已发表切面，两个矩、三个 Bloch 分量均以精确有理数核对。

## 三、直接计数物质路径

另用一种不按时间步更新振幅的方法重建位置分布。把一次历史的前 $n$ 个输入物质位排成词，首末位为 $a,b$，其中有 $x$ 个 1，构成 $p$ 段连续 1。对应的零段数为 $p+1-a-b$。令 $F(z,r)$ 是把 $z$ 分成 $r$ 个正整数的有序方式数，合法时为 $\binom{z-1}{r-1}$，规定 $F(0,0)=1$，其余无效输入为 0。最后混合出的物质为 $t$ 时，这组历史对振幅分子的贡献为

$$
F(x,p)F(n-x,p+1-a-b)
(-1)^{x-p+bt}\,i^{ja-kx}.
$$

每段长度为 $d$ 的连续 1 产生 $d-1$ 个相邻的 `11`，末尾还可能与 $t$ 再贡献一个负号。总分母为 $\sqrt{2^{n+1}}$。逐项合并足以重建所有 96 份无环绕分布。有限宽度时，再把同余的 $x$ 在**振幅层面**合并，核对 15,360 个循环指针分布、两种坐标和粒子态。先按概率合并只在交叉项消失时有效。

## 四、只能读到余数时，仍能估计什么

定义 $s_n$ 为在第 $0,\ldots,n-1$ 次回返面分别测粒子 Z 的期望平均。每个期望来自新的制备，完整演化到相应切面。第 0 项为 0，因为初始两边等权。每一步的下一圈中心触发期望是 $J_0-1/2+\langle Z\rangle/2$。所以 $J_0-1/2+s_n/2$ 是这些独立试验的平均。这个量无法从最后一只有限指针直接读出。

容量 N 的位置本征态在离散频率上等权。对每个频率，去共同相位后，第一节的角度为 $p_l=k\pi/4-\pi l/N$，$0\le l<N$。用离散平均代替积分，垂直旋转余项的界仍为 $\sqrt2/n$。沿轴项的两个系数是

$$
a_N=1-\frac{2}{N}\sum_l\frac1{3+\cos(2p_l)},\qquad
b_N=\frac1N\sum_l\frac{\sin(2p_l)}{3+\cos(2p_l)} .
$$

取 $r=-(3-2\sqrt2)$，展开

$$
\frac1{3+\cos z}=\frac1{2\sqrt2}\left(1+2\sum_{d\ge1}r^d\cos(dz)\right),\qquad
\frac{\sin z}{3+\cos z}=-2\sum_{d\ge1}r^d\sin(dz).
$$

等间距求和只保留 $N$ 的倍数。设 $(3+2\sqrt2)^N=C_N+S_N\sqrt2$、$D=C_N-(-1)^N\cos(kN\pi/2)$，几何级数给出

$$
a_N=1-S_N/D,\qquad b_N=-(-1)^N\sin(kN\pi/2)/D,\qquad
|s_n-a_Ns-b_Nh|\le\sqrt2/n .
$$

| N | 频率 k | $a_N$ | $b_N$ | 对应观测 |
|---:|---:|---:|---:|---|
| 1 | 0 | 1/2 | 0 | 没有独立计数记录 |
| 1 | 1 | 1/3 | 1/3 | 早期本征相位可改变平均 |
| 2 | 0 | 1/4 | 0 | 只留奇偶 |
| 2 | 1 | 1/3 | 0 | 仍可区分部分频率 |
| 4 | 任意 | 7/24 | 0 | 旧钟频率不改变这项观察 |
| 趋于无穷 | 任意 | $1-1/\sqrt2$ | 0 | 对应无环绕的系数 |

若 $4\mid N$，所有绕回项同相，故所有切面都看不到旧钟频率。否则取 $k=0,1$，上式中至少一个系数不同，可以选一个初始相位来区分它们。位置分辨率与反馈的关系并非简单单调。

[补测](../stlocal/current_trial.py)按整数递推列出 1 至 40 的所有极限系数。除已有 15,360 个前缀外，又选 10、11、13、17、19、23、25、27、33、37、40 个位置的指针，按实际坐标 $y$ 直接推进 256 圈。4 种输入相位、4 种频率、合计 45,056 个新增前缀，平方后用有理数检验误差上界。

```sh
python -m stlocal.current_trial
python -m stlocal.count_probe --size 4 --steps 8 --phase 0 --sector 1
```

两次极限操作回答不同的问题。无环绕的单次实验需要随观测窗口增长的存储。固定宽度时则改变了动力学，用多次制备的平均代替一次精确累计。两者平均系数接近，证据成本和可用的轨迹信息仍有区别。
