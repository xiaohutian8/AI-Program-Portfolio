#### The following practice code is intended for educational purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim, Ph.D.

# FastAPI Basic Syntax Practice Code

This package contains 6 practice examples, each of which can be run on its own to cover one of the 6 groups
in the `FastAPI Basic Syntax` document, plus 1 integrated exercise that connects all 6 (7 in total).
It is separate from the HAIC project (`project/`) and is built around a very small "Note API"
domain, so it runs immediately without TensorFlow or MLflow.

## Setup

```bash
python3.11 -m venv fastapi && source fastapi/bin/activate  # Windows: fastapi\Scripts\activate
cd fastapi_practice
pip install -r requirements.txt
```

For exercises 1-4 and 6, open http://localhost:8000/docs (Swagger UI), expand the relevant endpoint, call it directly with "Try it out", and check the response.

Exercises 5 and 7 are a little different because they include static file serving. For exercise 5, instead of Swagger, open http://localhost:8000/ in your browser and check that static/index.html is displayed and that /ping responds without being intercepted by the static files. Also check that the [startup] log appears in the server console. For exercise 7, check both the dashboard page at / and the API calls in /docs.

## Exercise List

```
fastapi_practice/
├── ex1_router_structure.py     # 1. App/router structure
│                                #    uvicorn ex1_router_structure:app --reload
├── ex2_request_methods.py      # 2. Three ways to receive a request
│                                #    uvicorn ex2_request_methods:app --reload
├── ex3_pydantic_schema.py      # 3. Defining schemas with Pydantic
│                                #    uvicorn ex3_pydantic_schema:app --reload
├── ex4_response_error.py       # 4. Responses and error handling
│                                #    uvicorn ex4_response_error:app --reload
├── ex5_lifecycle_static/        # 5. App lifecycle & static files
│   ├── main.py                  #    cd ex5_lifecycle_static && uvicorn main:app --reload
│   └── static/
│       └── index.html
├── ex6_run_docs.py              # 6. Running the server and auto-generated docs
│                                #    uvicorn ex6_run_docs:app --reload
└── ex7_integrated/               # Integrated exercise connecting all of 1-6
    ├── main.py                   #    cd ex7_integrated && uvicorn main:app --reload
    ├── schemas.py
    ├── routers/
    │   ├── health.py
    │   └── notes.py
    └── static/
        └── index.html
```

Check the docstring at the top of each file for the run command and what to click in `/docs` to verify the behavior.

Only one exercise can use port 8000 at a time, so stop the previous server with `Ctrl+C` before moving on
to the next exercise. If you want to use a different port, add an option such as `--port 8001`.

## Recommended Order

Run exercises 1-6 in order to see how the syntax of each section actually works, then use exercise 7
(`ex7_integrated/`) to see how the files are split up when all 6 live together in a single app.
The file structure of `ex7_integrated/` maps 1:1 to `project/serving_app/`
(see the table in the README). Once you understand this mapping, you will be able to grasp
"what is where" much faster when you open the HAIC practice code.
