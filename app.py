from collections import Counter
from pathlib import Path
import re

import pandas as pd
import streamlit as st


DATA_DIR = Path(__file__).parent / "data"

st.set_page_config(
    page_title="Tableau de bord Olist",
    page_icon="📦",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def load_data():
    """Load and join order-level and item-level data without multiplying rows."""
    orders = pd.read_csv(DATA_DIR / "olist_orders_dataset.csv")
    customers = pd.read_csv(DATA_DIR / "olist_customers_dataset.csv")
    items = pd.read_csv(DATA_DIR / "olist_order_items_dataset.csv")
    products = pd.read_csv(DATA_DIR / "olist_products_dataset.csv")
    reviews = pd.read_csv(DATA_DIR / "olist_order_reviews_dataset.csv")
    translations = pd.read_csv(
        DATA_DIR / "product_category_name_translation.csv",
        encoding="utf-8-sig",
    )

    date_columns = [
        "order_purchase_timestamp",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ]
    for column in date_columns:
        orders[column] = pd.to_datetime(orders[column], errors="coerce")

    order_data = orders.merge(
        customers[["customer_id", "customer_unique_id", "customer_state"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    item_data = (
        items.merge(
            products[["product_id", "product_category_name"]],
            on="product_id",
            how="left",
            validate="many_to_one",
        )
        .merge(
            translations,
            on="product_category_name",
            how="left",
            validate="many_to_one",
        )
    )
    item_data["category"] = (
        item_data["product_category_name_english"]
        .fillna(item_data["product_category_name"])
        .fillna("Non classé")
        .str.replace("_", " ", regex=False)
        .str.title()
    )

    item_summary = (
        item_data.groupby("order_id")
        .agg(
            item_revenue=("price", "sum"),
            freight_revenue=("freight_value", "sum"),
            item_count=("order_item_id", "count"),
        )
        .reset_index()
    )
    order_data = order_data.merge(
        item_summary,
        on="order_id",
        how="left",
        validate="one_to_one",
    )
    order_data[["item_revenue", "freight_revenue", "item_count"]] = order_data[
        ["item_revenue", "freight_revenue", "item_count"]
    ].fillna(0)

    review_data = reviews.copy()
    review_data["review_score"] = pd.to_numeric(
        review_data["review_score"], errors="coerce"
    )
    review_summary = (
        review_data.groupby("order_id")
        .agg(review_score=("review_score", "mean"))
        .reset_index()
    )
    order_data = order_data.merge(
        review_summary,
        on="order_id",
        how="left",
        validate="one_to_one",
    )
    return order_data, item_data, review_data


def local_number(value, decimals=0):
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")


def money(value):
    return f"R$ {local_number(value)}"


def top_words(texts, stop_words, limit=12):
    words = []
    for text in texts.dropna():
        words.extend(
            word
            for word in re.findall(r"[a-zA-ZÀ-ÿ]{3,}", text.casefold())
            if word not in stop_words
        )
    counts = Counter(words).most_common(limit)
    if not counts:
        return pd.Series(dtype="int64", name="Occurrences")
    return pd.Series(dict(counts), name="Occurrences").sort_values()


def relative_score(values, higher_is_better=True):
    percentile = values.rank(pct=True, method="average")
    if not higher_is_better:
        percentile = 1 - percentile
    score = pd.Series(1, index=values.index, dtype="int64")
    score.loc[percentile > 1 / 3] = 2
    score.loc[percentile > 2 / 3] = 3
    return score


orders, items, reviews = load_data()
valid_dates = orders["order_purchase_timestamp"].dropna()
if valid_dates.empty:
    st.error("Aucune date d'achat valide n'a été trouvée dans les fichiers de données.")
    st.stop()

min_date = valid_dates.min().date()
max_date = valid_dates.max().date()

st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; padding-bottom: 3rem;}
    [data-testid="stMetric"] {
        background: #000000;
        border: 1px solid #e6eaf0;
        padding: 1rem 1.1rem;
        border-radius: 0.75rem;
    }
    [data-testid="stMetricLabel"] {color: #526174;}
    .dashboard-subtitle {color: #64748b; font-size: 1.05rem;}
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Olist | Tableau de bord e-commerce")
st.markdown(
    '<p class="dashboard-subtitle">Ventes, expérience client et performance '
    "des livraisons sur la marketplace.</p>",
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Filtres")
    selected_dates = st.date_input(
        "Date d'achat",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    states = ["Tous les États"] + sorted(
        orders["customer_state"].dropna().unique()
    )
    selected_state = st.selectbox("État du client", states)
    st.caption(
        "Les ventes et le chiffre d'affaires par catégorie ne concernent que "
        "les commandes livrées."
    )

if isinstance(selected_dates, (tuple, list)):
    start_date = selected_dates[0]
    end_date = selected_dates[-1]
else:
    start_date = selected_dates
    end_date = selected_dates

start_timestamp = pd.Timestamp(start_date)
end_timestamp = pd.Timestamp(end_date) + pd.Timedelta(days=1)
filtered_orders = orders[
    orders["order_purchase_timestamp"].ge(start_timestamp)
    & orders["order_purchase_timestamp"].lt(end_timestamp)
]
if selected_state != "Tous les États":
    filtered_orders = filtered_orders[
        filtered_orders["customer_state"].eq(selected_state)
    ]

delivered = filtered_orders[filtered_orders["order_status"].eq("delivered")]
completed_revenue = delivered["item_revenue"].sum()
average_order_value = (
    completed_revenue / len(delivered) if not delivered.empty else 0
)
rated_orders = delivered[delivered["review_score"].notna()]
average_rating = rated_orders["review_score"].mean()
five_star_share = rated_orders["review_score"].eq(5).mean() * 100
delivered_ids = set(delivered["order_id"])

overview_tab, reviews_tab, customer_tab, forecast_tab, delivery_tab, quality_tab = (
    st.tabs(
        [
            "Synthèse",
            "Avis clients",
            "Segments clients",
            "Prévisions des ventes",
            "Livraison",
            "Qualité des produits",
        ]
    )
)

with overview_tab:
    st.subheader("En bref")
    single_metric = st.columns(1)
    single_metric[0].metric(
        "Ventes de produits (commandes livrées)",
        money(completed_revenue),
    )
    metric_columns = st.columns(3)
    metric_columns[0].metric(
        "Commandes livrées",
        local_number(len(delivered)),
    )
    metric_columns[1].metric("Panier moyen", money(average_order_value))
    metric_columns[2].metric(
        "Note moyenne",
        f"{local_number(average_rating, 2)} / 5"
        if pd.notna(average_rating)
        else "Non disponible",
        help="Moyenne des notes disponibles, sur une échelle de 1 à 5.",
    )

    st.divider()
    left_column, right_column = st.columns([1.55, 1])

    with left_column:
        st.subheader("Évolution du chiffre d'affaires")
        if delivered.empty:
            st.info("Aucune commande livrée ne correspond aux filtres sélectionnés.")
        else:
            monthly_revenue = (
                delivered.set_index("order_purchase_timestamp")["item_revenue"]
                .resample("MS")
                .sum()
                .rename("Ventes de produits (R$)")
            )
            st.line_chart(monthly_revenue, use_container_width=True)
            st.caption(
                "Ventes mensuelles de produits (prix des articles) ; les frais "
                "de livraison et les commandes non livrées sont exclus."
            )

    with right_column:
        st.subheader("Satisfaction client")
        if not rated_orders.empty:
            rating_counts = (
                rated_orders["review_score"]
                .value_counts()
                .reindex([1, 2, 3, 4, 5], fill_value=0)
                .rename_axis("Note")
                .rename("Nombre de notes")
            )
            st.bar_chart(rating_counts, use_container_width=True)
            st.metric(
                "Part des avis 5 étoiles",
                f"{local_number(five_star_share, 1)}%",
            )
            st.caption(
                "Le NPS n'est pas disponible : l'enquête recueille des notes "
                "de 1 à 5, et non la note de recommandation de 0 à 10 requise."
            )
        else:
            st.info("Aucun avis client ne correspond aux filtres sélectionnés.")

    st.divider()
    category_column, delivery_column = st.columns([1.15, 1])

    with category_column:
        st.subheader("Principales catégories de produits")
        category_revenue = (
            items[items["order_id"].isin(delivered_ids)]
            .groupby("category")["price"]
            .sum()
            .sort_values(ascending=False)
            .head(10)
            .sort_values()
            .rename("Ventes de produits (R$)")
        )
        if category_revenue.empty:
            st.info("Aucune vente par catégorie ne correspond aux filtres sélectionnés.")
        else:
            st.bar_chart(category_revenue, use_container_width=True)
            st.caption("10 premières catégories selon les ventes de produits livrés.")

    with delivery_column:
        st.subheader("Performance des livraisons")
        overview_delivery = delivered.dropna(
            subset=[
                "order_delivered_customer_date",
                "order_estimated_delivery_date",
            ]
        ).copy()
        if overview_delivery.empty:
            st.info(
                "Aucune livraison terminée avec des dates valides ne correspond "
                "aux filtres sélectionnés."
            )
        else:
            overview_delivery["delivery_days"] = (
                overview_delivery["order_delivered_customer_date"]
                - overview_delivery["order_purchase_timestamp"]
            ).dt.total_seconds() / 86400
            overview_delivery["late"] = (
                overview_delivery["order_delivered_customer_date"]
                > overview_delivery["order_estimated_delivery_date"]
            )
            delivery_metrics = st.columns(2)
            delivery_metrics[0].metric(
                "Livrées après la date prévue",
                f"{local_number(overview_delivery['late'].mean() * 100, 1)}%",
            )
            delivery_metrics[1].metric(
                "Délai moyen de livraison",
                f"{local_number(overview_delivery['delivery_days'].mean(), 1)} "
                "jours",
            )
            st.caption(
                f"Calculé sur {len(overview_delivery):,} commandes livrées "
                "avec une date réelle et une date prévue."
            )

    with st.expander("À propos de ces indicateurs"):
        st.markdown(
            """
            - **Ventes de produits livrés** : somme des prix des articles des
              commandes livrées ; les frais de livraison sont exclus.
            - **Panier moyen** : ventes de produits livrés divisées par le
              nombre de commandes livrées.
            - **Satisfaction client** : notes disponibles de 1 à 5. Le NPS ne
              peut pas être calculé à partir de cette échelle.
            - **Retard de livraison** : comparaison entre la date de livraison
              réelle au client et la date prévue.
            """
        )

with reviews_tab:
    st.subheader("Commentaires et participation aux avis")
    selected_order_ids = set(filtered_orders["order_id"])
    selected_reviews = reviews[reviews["order_id"].isin(selected_order_ids)].copy()
    selected_reviews["review_score"] = pd.to_numeric(
        selected_reviews["review_score"], errors="coerce"
    )
    comment_mask = (
        selected_reviews["review_comment_message"].fillna("").str.strip().ne("")
    )
    comment_reviews = selected_reviews[comment_mask].copy()
    comment_share = (
        len(comment_reviews) / len(selected_reviews) * 100
        if not selected_reviews.empty
        else 0
    )
    review_metrics = st.columns(3)
    review_metrics[0].metric("Avis", local_number(len(selected_reviews)))
    review_metrics[1].metric(
        "Commentaires écrits",
        local_number(len(comment_reviews)),
    )
    review_metrics[2].metric(
        "Avis avec un commentaire",
        f"{local_number(comment_share, 1)}%",
    )

    st.caption(
        "Le comptage des termes est exploratoire et ne constitue pas une "
        "analyse automatique du sentiment. Les commentaires sont principalement "
        "en portugais ; le filtrage des mots courants est approximatif."
    )
    stop_words = set(
        """
        para com uma uns umas que por mais muito como mas dos das nos nas
        pelo pela pelos pelas seu sua seus suas esta este isso isso aqui ali
        sim tem tenho tinha foram foi ser estar quando onde porque
        """.split()
    )
    positive_texts = comment_reviews.loc[
        comment_reviews["review_score"].ge(4), "review_comment_message"
    ]
    negative_texts = comment_reviews.loc[
        comment_reviews["review_score"].le(2), "review_comment_message"
    ]
    positive_terms = top_words(positive_texts, stop_words)
    negative_terms = top_words(negative_texts, stop_words)
    terms_column, critical_column = st.columns(2)
    with terms_column:
        st.markdown("**Termes fréquents dans les avis de 4–5 étoiles**")
        if positive_terms.empty:
            st.info("Aucun commentaire bien noté dans cette sélection.")
        else:
            st.bar_chart(positive_terms, use_container_width=True)
    with critical_column:
        st.markdown("**Termes fréquents dans les avis de 1–2 étoiles**")
        if negative_terms.empty:
            st.info("Aucun commentaire mal noté dans cette sélection.")
        else:
            st.bar_chart(negative_terms, use_container_width=True)

    st.markdown("**Commentaires récents associés à une note de 1–2 étoiles**")
    low_rating_comments = comment_reviews[
        comment_reviews["review_score"].le(2)
    ][
        [
            "review_score",
            "review_comment_title",
            "review_comment_message",
        ]
    ].head(100)
    if low_rating_comments.empty:
        st.info("Aucun commentaire associé à une note de 1–2 étoiles.")
    else:
        st.dataframe(
            low_rating_comments.rename(
                columns={
                    "review_score": "Note",
                    "review_comment_title": "Titre",
                    "review_comment_message": "Commentaire",
                }
            ),
            hide_index=True,
            use_container_width=True,
        )

with customer_tab:
    st.subheader("Segments clients et participation aux avis")
    if delivered.empty:
        st.info("Aucune commande livrée ne correspond aux filtres sélectionnés.")
    else:
        buyers = (
            delivered.dropna(subset=["customer_unique_id"])
            .groupby("customer_unique_id")
            .agg(
                last_purchase=("order_purchase_timestamp", "max"),
                order_count=("order_id", "nunique"),
                sales=("item_revenue", "sum"),
            )
            .reset_index()
        )
        if buyers.empty:
            st.info("Aucun identifiant client n'est disponible pour cette sélection.")
        else:
            reference_date = delivered["order_purchase_timestamp"].max()
            buyers["recency_days"] = (
                reference_date - buyers["last_purchase"]
            ).dt.days
            buyers["recency_score"] = relative_score(
                buyers["recency_days"], higher_is_better=False
            )
            buyers["frequency_score"] = buyers["order_count"].clip(upper=3)
            buyers["monetary_score"] = relative_score(buyers["sales"])
            buyers["rfm_score"] = (
                buyers["recency_score"]
                + buyers["frequency_score"]
                + buyers["monetary_score"]
            )
            buyers["segment"] = buyers["rfm_score"].map(
                lambda score: (
                    "Meilleurs clients"
                    if score >= 8
                    else "À développer"
                    if score >= 6
                    else "À réactiver"
                )
            )

            customer_metrics = st.columns(3)
            customer_metrics[0].metric(
                "Acheteurs uniques",
                local_number(len(buyers)),
            )
            customer_metrics[1].metric(
                "Part des acheteurs récurrents",
                f"{local_number(buyers['order_count'].gt(1).mean() * 100, 1)}%",
            )
            customer_metrics[2].metric(
                "Ventes moyennes par acheteur",
                money(buyers["sales"].mean()),
            )
            st.bar_chart(
                buyers["segment"]
                .value_counts()
                .rename("Nombre de clients"),
                use_container_width=True,
            )
            st.caption(
                "Les segments de type RFM reposent sur la récence, la fréquence "
                "des commandes et les ventes. Les scores suivent des règles et "
                "sont relatifs à la période sélectionnée ; ce ne sont pas des "
                "groupes issus d'un modèle d'apprentissage automatique."
            )

        st.markdown("**Commandes avec ou sans avis associé**")
        feedback = delivered.copy()
        feedback["feedback_status"] = feedback["review_score"].notna().map(
            {True: "Avis associé", False: "Sans avis associé"}
        )
        feedback_summary = feedback.groupby("feedback_status").agg(
            Delivered_orders=("order_id", "nunique"),
            Average_item_sales=("item_revenue", "mean"),
            Average_review=("review_score", "mean"),
        )
        complete_delivery = feedback.dropna(
            subset=[
                "order_delivered_customer_date",
                "order_estimated_delivery_date",
            ]
        ).copy()
        if not complete_delivery.empty:
            complete_delivery["late"] = (
                complete_delivery["order_delivered_customer_date"]
                > complete_delivery["order_estimated_delivery_date"]
            )
            late_rates = (
                complete_delivery.groupby("feedback_status")["late"]
                .mean()
                .mul(100)
                .rename("Late_delivery_share_pct")
            )
            feedback_summary = feedback_summary.join(late_rates)
        st.dataframe(
            feedback_summary.reset_index().rename(
                columns={
                    "feedback_status": "Statut de l'avis",
                    "Delivered_orders": "Commandes livrées",
                    "Average_item_sales": "Ventes moyennes des articles (R$)",
                    "Average_review": "Note moyenne",
                    "Late_delivery_share_pct": "Part des livraisons en retard (%)",
                }
            ),
            hide_index=True,
            use_container_width=True,
        )
        st.caption(
            "Cette comparaison montre uniquement une association : l'absence "
            "d'avis ne permet pas de savoir si le client était satisfait ou "
            "mécontent, ni pourquoi il n'a pas laissé d'avis."
        )

with forecast_tab:
    st.subheader("Prévisions des ventes de produits livrés")
    if delivered.empty:
        st.info("Aucune commande livrée ne correspond aux filtres sélectionnés.")
    else:
        monthly_sales = (
            delivered.set_index("order_purchase_timestamp")["item_revenue"]
            .resample("MS")
            .sum()
            .rename("Ventes observées (R$)")
        )
        if len(monthly_sales) < 3:
            st.line_chart(monthly_sales, use_container_width=True)
            st.info(
                "Sélectionnez au moins trois mois pour calculer une prévision "
                "de référence."
            )
        else:
            forecast_values = [monthly_sales.tail(3).mean()] * 3
            forecast_dates = pd.date_range(
                monthly_sales.index[-1] + pd.offsets.MonthBegin(1),
                periods=3,
                freq="MS",
            )
            forecast = pd.Series(
                forecast_values,
                index=forecast_dates,
                name="Référence : moyenne mobile sur 3 mois (R$)",
            )
            forecast_chart = pd.concat(
                [
                    monthly_sales,
                    forecast.rename("Prévision de référence (R$)"),
                ],
                axis=1,
            )
            forecast_chart.loc[
                monthly_sales.index[-1], "Prévision de référence (R$)"
            ] = monthly_sales.iloc[-1]
            st.line_chart(forecast_chart, use_container_width=True)
            forecast_columns = st.columns(2)
            forecast_columns[0].metric(
                "Prévision de référence pour le mois prochain",
                money(forecast.iloc[0]),
            )
            forecast_columns[1].metric(
                "Total prévu sur trois mois",
                money(forecast.sum()),
            )
            st.dataframe(
                forecast.rename("Ventes de référence (R$)")
                .rename_axis("Mois prévisionnel")
                .reset_index(),
                hide_index=True,
                use_container_width=True,
            )
            st.caption(
                "Prévision simple : les ventes de chacun des trois prochains "
                "mois sont estimées par la moyenne des trois derniers mois "
                "observés. La saisonnalité, la croissance et les facteurs "
                "externes ne sont pas modélisés."
            )

with delivery_tab:
    st.subheader("Performance des livraisons")
    delivery_data = delivered.dropna(
        subset=[
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ]
    ).copy()
    if delivery_data.empty:
        st.info(
            "Aucune livraison terminée avec des dates valides ne correspond "
            "aux filtres sélectionnés."
        )
    else:
        delivery_data["delivery_days"] = (
            delivery_data["order_delivered_customer_date"]
            - delivery_data["order_purchase_timestamp"]
        ).dt.total_seconds() / 86400
        delivery_data["late"] = (
            delivery_data["order_delivered_customer_date"]
            > delivery_data["order_estimated_delivery_date"]
        )
        delivery_metrics = st.columns(3)
        delivery_metrics[0].metric(
            "Livrées après la date prévue",
            f"{local_number(delivery_data['late'].mean() * 100, 1)}%",
        )
        delivery_metrics[1].metric(
            "Délai moyen de livraison",
            f"{local_number(delivery_data['delivery_days'].mean(), 1)} jours",
        )
        delivery_metrics[2].metric(
            "Commandes avec dates de livraison",
            local_number(len(delivery_data)),
        )

        delivery_month = (
            delivery_data.set_index("order_delivered_customer_date")["late"]
            .resample("MS")
            .mean()
            .mul(100)
            .rename("Part des livraisons en retard (%)")
        )
        st.markdown("**Retards par mois de livraison**")
        st.line_chart(delivery_month, use_container_width=True)

        bins = [-1, 3, 7, 14, 21, 30, 45, 60, float("inf")]
        labels = [
            "0–3",
            "4–7",
            "8–14",
            "15–21",
            "22–30",
            "31–45",
            "46–60",
            "Plus de 60",
        ]
        delivery_buckets = (
            pd.cut(delivery_data["delivery_days"], bins=bins, labels=labels)
            .value_counts(sort=False)
            .rename("Commandes")
        )
        st.markdown("**Délai entre l'achat et la livraison (jours)**")
        st.bar_chart(delivery_buckets, use_container_width=True)

        state_delivery = (
            delivery_data.groupby("customer_state")
            .agg(
                delivered_orders=("order_id", "nunique"),
                late_share=("late", "mean"),
            )
            .query("delivered_orders >= 20")
            .sort_values("late_share", ascending=False)
            .head(10)
        )
        if not state_delivery.empty:
            st.markdown("**États où la part des retards est la plus élevée**")
            st.bar_chart(
                state_delivery["late_share"]
                .mul(100)
                .sort_values()
                .rename("Part des livraisons en retard (%)"),
                use_container_width=True,
            )
        st.caption(
            "Une livraison est considérée en retard lorsque la date de remise "
            "au client est postérieure à la date estimée."
        )

with quality_tab:
    st.subheader("Satisfaction client par catégorie")
    if delivered.empty:
        st.info("Aucune commande livrée ne correspond aux filtres sélectionnés.")
    else:
        category_items = items[items["order_id"].isin(delivered_ids)].merge(
            delivered[["order_id", "review_score"]],
            on="order_id",
            how="left",
            validate="many_to_one",
        )
        category_sales = category_items.groupby("category")["price"].sum()
        category_order_reviews = (
            category_items.dropna(subset=["review_score"])
            .groupby(["category", "order_id"], as_index=False)
            .agg(review_score=("review_score", "first"))
        )
        category_quality = (
            category_order_reviews.groupby("category")
            .agg(
                reviewed_orders=("order_id", "nunique"),
                average_review=("review_score", "mean"),
                low_rating_share=(
                    "review_score",
                    lambda scores: scores.le(2).mean() * 100,
                ),
            )
            .join(category_sales.rename("sales"))
            .sort_values("low_rating_share", ascending=False)
        )
        enough_reviews = category_quality[
            category_quality["reviewed_orders"] >= 20
        ].head(10)
        if enough_reviews.empty:
            st.info(
                "Aucune catégorie ne compte 20 commandes évaluées dans cette "
                "sélection ; le tableau est affiché sans classer un échantillon "
                "trop réduit."
            )
        else:
            st.markdown(
                "**Catégories avec la plus forte part de notes de 1–2 étoiles** "
                "(au moins 20 commandes évaluées)"
            )
            st.bar_chart(
                enough_reviews["low_rating_share"]
                .sort_values()
                .rename("Avis de 1–2 étoiles (%)"),
                use_container_width=True,
            )
        st.dataframe(
            category_quality.reset_index()
            .rename(
                columns={
                    "category": "Catégorie",
                    "reviewed_orders": "Commandes évaluées",
                    "average_review": "Note moyenne",
                    "low_rating_share": "Part des notes de 1–2 étoiles (%)",
                    "sales": "Ventes des commandes livrées (R$)",
                }
            )
            .round(2),
            hide_index=True,
            use_container_width=True,
        )
        st.caption(
            "La note d'une commande est associée à chacune de ses catégories. "
            "Une note faible peut refléter l'expérience de livraison ou de "
            "service, et ne prouve pas un défaut du produit."
        )
