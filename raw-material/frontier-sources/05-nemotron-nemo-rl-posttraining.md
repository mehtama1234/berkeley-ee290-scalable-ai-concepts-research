# Frontier Source 05: Post-Training Data, NeMo RL/Gym & Nemotron 3 Nano

- **Primary URLs:**
  - NVIDIA Nemotron 3 Nano Technical Report: https://research.nvidia.com/labs/nemotron/files/NVIDIA-Nemotron-3-Nano-Technical-Report.pdf (Dec 2025)
  - NVIDIA Nemotron 3 White Paper: https://research.nvidia.com/labs/nemotron/files/NVIDIA-Nemotron-3-White-Paper.pdf (Dec 2025)
  - NeMo RL Toolkit: https://github.com/nvidia-nemo/rl
  - Nemotron 3 Nano Omni Blog: https://developer.nvidia.com/blog/nvidia-nemotron-3-nano-omni-powers-multimodal-agent-reasoning-in-a-single-efficient-open-model/ (Apr 2026)
  - Course Link: L12 (Pre-Training Nano-V3), L13–L17 (Post-Training Lifecycle, SFT Data, NeMo Data Designer, NeMo RL + NeMo Gym, Nemotron-NanoV3).
- **Inspection Scope:** `selected_sections_read` (verified NVIDIA docs, Hugging Face model card, and technical summaries)

## Verified Claims & Numbers
1. **Hybrid Sparse Architecture (Nemotron 3 Nano 30B-A3B):** Combines Mamba-Transformer hybrid layers with Mixture-of-Experts, holding **30B total parameters** while activating only **~3B parameters per query**, supporting up to **256K context** in Nano Omni.
2. **Post-Training Stack:** Uses **NeMo AutoModel** for LoRA/SFT, **NeMo RL** for GRPO/MPO/DPO reinforcement learning, and **NeMo Gym** for verifiable RL environments and datasets.
3. **Agentic Benchmark Jump:** On OSWorld (GUI agents), Nemotron 3 Nano Omni jumps from **11.1 to 47.4 points** over Nemotron Nano V2 VL, with reported throughput up to **9x higher** than Qwen3-Omni at matched interactivity levels.
4. **Synthetic Data & Multi-Teacher Pipelines:** Modern open post-training pipelines increasingly synthesize and filter SFT/RL trajectories across multiple teacher models and domain-specific verifiers rather than relying solely on human preference labels.
