<p align="center">
  <img src="docs/owl-logo.png" alt="CampusConnect owl logo" width="110">
</p>

<h1 align="center">CampusConnect</h1>

<p align="center">
  An AI chatbot for students at Inland Norway University (INN), built as a Chrome extension with a Python RAG backend.
</p>

---

When we started at INN, we noticed that the information you need as a new student is spread across lots of different places: inn.no, Canvas, Studentweb, TimeEdit, SINN and more. Finding out when the library closes or how to get a student card often meant opening ten tabs.

CampusConnect puts all of that in one place. It's a small owl button in the corner of the browser. You ask a question in Norwegian or English, and it answers based on a knowledge base we put together from official INN and SINN information.

This was a group project in Machine Learning 2 at INN, spring 2026.

<p align="center">
  <img src="docs/screenshots.png" alt="The CampusConnect popup: the welcome screen and an answer about the library's opening hours" width="600">
</p>

## Features

- Chat in a popup from the extension icon, or through a floating owl widget on the page
- Answers in the same language you ask in (Norwegian or English)
- Remembers the conversation, so you can ask follow-up questions
- Answers are based on 22 curated knowledge files (exams, library, parking, canteen, student housing, IT support and more), not on whatever the model happens to know
- If the language model is down, it falls back to showing the most relevant parts of the knowledge base, so you always get some kind of answer
- The API key stays on the server and is never exposed in the extension

## How it works

```mermaid
flowchart LR
    U[Student] --> E[Chrome extension<br/>popup + owl widget]
    E -->|POST /chat| B[FastAPI backend<br/>on Render]
    B --> R[RAG pipeline<br/>TF-IDF + reranking]
    R --> K[(22 knowledge<br/>files in Markdown)]
    R -->|context + question| L[Groq LLM<br/>Llama 3.3 70B]
    L --> B --> E --> U
```

When a message reaches the `/chat` endpoint, the backend goes through these steps:

1. **Language detection and query expansion.** It checks whether the question is Norwegian or English and adds translations and word forms, so for example "group room" also searches for "grupperom".
2. **Search.** The knowledge files are split into chunks by heading (about 900 characters each) and indexed with TF-IDF using word unigrams and bigrams. The query is compared to every chunk with cosine similarity, and the 32 best candidates are kept.
3. **Reranking.** Chunks are boosted if keywords appear in the heading or match the type of question (like "when does..."). The top 8 are kept.
4. **Context.** The top chunks are combined into one block, each labeled with the file it came from.
5. **Answer.** The context, the question and the recent chat history are sent to Llama 3.3 70B through the Groq API. The model is told to use only the context for facts about INN.
6. **Fallback.** If the API call fails, the best matching chunks are returned directly.

## Tech stack

| Part | Built with |
|---|---|
| Extension | JavaScript, HTML, CSS, Chrome Manifest V3 |
| Backend | Python 3.11, FastAPI, Uvicorn, httpx |
| Retrieval | scikit-learn (TF-IDF, cosine similarity), NumPy |
| Language model | Llama 3.3 70B through the Groq API |
| Hosting | Render (free tier) |

## Project structure

```
backend/
  server.py        API, language detection, sessions and the LLM call
  rag.py           chunking, TF-IDF index and retrieval
  knowledge/       the knowledge base (22 Markdown files)
extension/
  manifest.json    Chrome extension config
  popup.*          the popup window
  content.*        the floating owl widget
render.yaml        deployment config for Render
```

## Run it yourself

### 1. Load the extension

1. Open `chrome://extensions/` in Chrome
2. Turn on **Developer mode** (top right)
3. Click **Load unpacked** and select the `extension` folder
4. Click the extension icon, or the owl button in the bottom right of a page

By default the extension talks to our backend on Render. It runs on the free plan and goes to sleep when nobody uses it, so the first answer can take 30 to 60 seconds.

### 2. Run the backend locally (optional)

You need Python 3.11.

```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

export GROQ_API_KEY="your-key"  # optional, see below
uvicorn server:app --host 127.0.0.1 --port 8000 --reload
```

Check that it works by opening http://127.0.0.1:8000/health. It should say `"ok": true` and that it loaded 22 files.

Then open the extension popup, go to settings and change the server URL to `http://127.0.0.1:8000`.

You can get a free Groq key at [console.groq.com](https://console.groq.com). Without a key the server still works, but it only shows the most relevant parts of the knowledge base instead of a written answer.

## What we learned

The project went through three versions. First we used an AI tool to generate a basic extension, just to learn how Chrome extensions are put together. Then we rewrote it and called the API straight from the extension, and found out that this exposes the API key to anyone who opens the code. That's why the final version has its own backend that keeps the key on the server.

We also learned to scope down. The original plan had live data, calendar integration and campus maps. After talking with our teachers, we focused on getting one thing working really well instead: good answers to common student questions.

Handling Norwegian properly took more work than expected, since æ, ø and å, different word forms and two languages all had to work in the search.

## Team

Built by a team of four students in the bachelor's programme *Artificial Intelligence – Development and Application* at INN.

<!-- TODO: fill in the names and GitHub usernames of the whole team before the repo is made public -->

I ([@wilhelmringstad](https://github.com/wilhelmringstad)) was the project lead. I organized the team and the meetings, set up the project structure and architecture, deployed the backend on Render, and worked with MongoDB in an earlier version of the project.

The knowledge base is based on public information from inn.no and SINN. CampusConnect is a student project and is not affiliated with INN University.
