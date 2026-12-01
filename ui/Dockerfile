FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

WORKDIR /app/ui

COPY requirements.txt constraints.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c constraints.txt

COPY . .

# Run without root. Streamlit needs a home directory it can write to.
RUN useradd --uid 10001 --create-home app
USER 10001:10001

EXPOSE 8501

CMD ["streamlit", "run", "app.py"]
