import pandas as pd
import streamlit as st

st.title("Import test")

file = st.file_uploader("Upload expense file", type=["csv", "xlsx"])

if file is not None:
    try:
        if file.name.lower().endswith(".csv"):
            df = pd.read_csv(file)
        else:
            df = pd.read_excel(file)

        df.columns = df.columns.str.strip().str.lower()
        st.write("Columns found:", list(df.columns))
        st.dataframe(df.head())

        missing = {"date", "description", "amount"} - set(df.columns)
        if missing:
            st.error(f"Missing columns: {missing}")
        else:
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["amount"] = pd.to_numeric(
                df["amount"].astype(str).str.replace(r"[^\d.\-]", "", regex=True),
                errors="coerce",
            )
            bad = df[["date", "amount"]].isna().any(axis=1)
            if bad.any():
                st.warning(f"Skipped {bad.sum()} rows with a bad date or amount")

            if st.button("Save transactions"):
                st.session_state["transactions"] = df[~bad]
                st.success(f"Saved {(~bad).sum()} transactions")
    except Exception as e:
        st.exception(e)  # shows the real error

if "transactions" in st.session_state:
    st.subheader("Saved data")
    st.dataframe(st.session_state["transactions"])