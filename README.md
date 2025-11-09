# 🚀 Groq Optimizer v5 Ultimate (English Only)

> **Professional prompt engineering tool** powered by Groq API — built on a **role-based neural factory architecture** with strict functional separation.

![Groq Optimizer](https://via.placeholder.com/800x400/667eea/ffffff?text=Groq+Optimizer+v5+Ultimate)

## 🌟 Features

- ✅ **English-only interface** — no language switcher, clean and focused  
- 🤖 **Multi-model support**: GPT-OSS 120B, Llama 3.3, Qwen, Kimi, Mixtral, and more  
- 📊 **Real-time token monitoring** (minute & daily usage with visual progress)  
- 🕒 **Configurable rate limits** (Groq defaults: 6K/min, 500K/day)  
- 📚 **Searchable history** with per-request stats  
- 🔑 **Secure API key management** (local storage only)  
- ⚙️ **Fine-tuned controls**: `temperature`, `max_tokens`  
- 📱 **Responsive UI** — works on tablets and desktops  

---

## 🧠 Architecture Highlights

This project is built on a **modular, role-specialized prompting architecture** — internally called a **“Factory of Coders”**:

- Each AI agent has a **clear functional role**: planner, coder, reviewer, optimizer  
- Prompts are **assembled from reusable, role-specific components**  
- Supports **multi-model orchestration** (e.g., Llama for logic + GPT-OSS for refinement)  
- Designed for **structured, team-style AI collaboration**

> 💡 **Note**: This public version is a **lightweight demo** of the core architecture.  
> Full implementations include **RAG**, **predefined prompt templates**, **OpenRouter integration**, and **Ollama support**.

I’m happy to **adapt the codebase to your team’s development style**, coding standards, or pipeline — whether you prefer Pydantic, Docker, type hints, or Flask blueprints.

---

## 🔑 Get Your Groq API Key

1. Go to **[https://console.groq.com](https://console.groq.com)**  
2. Sign up (Google/GitHub supported)  
3. Navigate to **API Keys** → **Create API Key**  
4. Copy the key (starts with `gsk_...`)

> ⚠️ **Never commit API keys to Git!** They are stored locally only.

---

## ▶️ Quick Start

### Prerequisites
- Python **≥ 3.9**
- A **Groq API key** (see above)



# Run the app
# 1. Clone the repository (after publishing)
git clone https://github.com/YOUR_USERNAME/groq-optimizer.git
cd groq-optimizer

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Run the app
python web_groq_v5_ultimate_en_only.py
✅ Open your browser: http://localhost:5000

First Use
Go to 🔑 API Keys → paste your Groq key
Return to 🎯 Generate
Select a model (e.g., GPT-OSS 120B 🥇)
Enter your prompt → click 🚀 Generate

groq-optimizer/
├── web_groq_v5_ultimate_en_only.py  # Single-file Flask app (English only)
├── requirements.txt                 # Python dependencies
├── .gitignore                       # Excludes secrets & logs
└── README.md                        # This file

📜 License
MIT License

Copyright (c) 2025 Ivan Pashkovski

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

📝 Author
Ivan Pashkovski – Full-Stack Developer
📧 iva181965@gmail.com
📞 +375(029) 390-07-16

Never commit secret files
This app stores API keys and usage data in local JSON files.
These files are automatically ignored via .gitignore.
If you fork or clone this repo, create your own api_keys.json locally — it will not be tracked. 

