#### The following practice code is intended for learning purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

"""
Pattern ⑦ RAG (Retrieval-Augmented Generation)
=========================================

Why it is needed
-----------
The model does not know information after its training cutoff or private data such as internal documents.
If you embed documents, store them in a vector DB, retrieve only the parts related to the question, and pass them
along in the prompt, you can make the model answer based on those documents.

Core concepts
---------
If you embed documents, store them in a vector DB, retrieve only the parts related to the question, and pass them
along.

Core API
--------
- Chroma / vector DB
- Retriever (vectorstore.as_retriever())
- RunnableParallel(context, question)

How to run
---------
    pip install -r requirements.txt
    export OPENAI_API_KEY="sk-..."
    python pattern7_rag.py

Practice scenario (applying internal document search)
------------------------------------
1. Store the provided document set directly in the vector DB and set up retrieval.
2. Change the question and check whether the retriever actually fetches relevant documents.
3. Modify the prompt of the complete RAG template to fit the internal document search scenario.
"""

import os
from dotenv import load_dotenv

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnableParallel, RunnablePassthrough
from langchain_chroma import Chroma
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

load_dotenv()


# Practice item 1: the provided document set (example excerpt of company employment rules). In practice, load internal
# documents and put them here (e.g., load PDF/Notion, etc. with langchain_community.document_loaders).
COMPANY_DOCS = [
    Document(page_content="15 days of annual leave are granted every year based on the hire date, and employees with less than one year of service "
                           "earn 1 day for each month of perfect attendance."),
    Document(page_content="Sick leave can be used for up to 10 days per year, and using it for 3 or more consecutive days "
                           "requires submitting a medical certificate."),
    Document(page_content="Maternity leave is 90 days according to the legal standard, and paternity leave for a spouse's childbirth is "
                           "10 days."),
    Document(page_content="Remote work is allowed up to 2 times a week with team leader approval, and must be requested in advance "
                           "through the internal system."),
    Document(page_content="Lunch time is from 12:00 to 13:00, and can be adjusted flexibly within a one-hour range "
                           "by agreement within each team."),
]


def format_docs(docs: list[Document]) -> str:
    """Join the retrieved Document list into a single string that fits nicely into the prompt."""
    return "\n---\n".join(d.page_content for d in docs)


def build_rag_chain():
    # 1) Embed the documents and store them in the vector DB (Chroma).
    vectorstore = Chroma.from_documents(COMPANY_DOCS, OpenAIEmbeddings())

    # 2) A retriever that fetches the k documents most relevant to the question.
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})

    # Practice item 3: the prompt can be modified to fit the internal document search scenario.
    prompt = ChatPromptTemplate.from_template(
        "Answer the question by referring to the internal documents below. If it is not in the documents, "
        "answer 'This cannot be confirmed in the documents.'\n\n"
        "Documents:\n{context}\n\nQuestion: {question}"
    )
    model = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    parser = StrOutputParser()

    # 3) With RunnableParallel, fill "retrieved documents (context)" and "original question (question)"
    #    into the prompt at the same time. RunnablePassthrough() passes the input through unchanged.
    rag_chain = (
        RunnableParallel(context=retriever | format_docs, question=RunnablePassthrough())
        | prompt
        | model
        | parser
    )
    return rag_chain, retriever


def demo_retrieval_only(retriever, question: str) -> None:
    """Practice 2: check directly which documents the retriever actually fetches."""
    print(f"[Question] {question}")
    docs = retriever.invoke(question)
    for i, d in enumerate(docs, start=1):
        print(f"  Retrieved document {i}: {d.page_content}")
    print()


def demo_full_rag(rag_chain, question: str) -> None:
    print(f"[Question] {question}")
    answer = rag_chain.invoke(question)
    print(f"[Answer] {answer}\n")


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. "
            "Create a .env file or set it with `export OPENAI_API_KEY=sk-...`, then run again."
        )

    rag_chain, retriever = build_rag_chain()

    print("=== Practice 2. Checking the retriever on its own ===")
    demo_retrieval_only(retriever, "How do I apply for remote work?")
    demo_retrieval_only(retriever, "When do salary raises happen?")  # question not in the documents

    print("=== Full RAG chain (retrieval + answer generation) ===")
    demo_full_rag(rag_chain, "What are the company's leave policies?")
    demo_full_rag(rag_chain, "When do salary raises happen?")

    print(
        "Note: the second question (salary raise) is not in COMPANY_DOCS, so "
        "it is expected to produce an answer close to 'This cannot be confirmed in the documents.' "
        "Making it 'say it doesn't know when it doesn't know' like this is also a key part of RAG prompt design."
    )
