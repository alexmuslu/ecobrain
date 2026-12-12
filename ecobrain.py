# ecobrain.py
"""Efficiency classifiers: learn whether a heating hour is High-, Medium- or Low-Efficient."""
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelBinarizer
from sklearn.tree import DecisionTreeClassifier

CLASSIFIER_FEATURES = ['heater_kw', 'rising_heat', 'energy_kwh_total', 'temperature_lack', 'humidity_lack']


def train_efficiency_classifier(df, log):
    """Train three classifiers on the efficiency labels and return the best one, retrained on all rows."""
    X = df[CLASSIFIER_FEATURES]
    y = df['efficiency']
    if y.nunique() < 2:
        log("Every row has the same efficiency label, so there is nothing to classify.")
        return None, None

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    models = {
        'Logistic Regression': LogisticRegression(max_iter=1000),
        'Decision Tree': DecisionTreeClassifier(random_state=42),
        'Random Forest': RandomForestClassifier(random_state=42),
    }

    label_binarizer = LabelBinarizer().fit(y)  # all classes, so test and prediction shapes always match
    rows = []
    for name, model in models.items():
        model.fit(X_train, y_train)
        predicted = model.predict(X_test)
        rows.append({
            'Model': name,
            'Accuracy': accuracy_score(y_test, predicted),
            'Precision': precision_score(y_test, predicted, average='weighted', zero_division=0),
            'Recall': recall_score(y_test, predicted, average='weighted', zero_division=0),
            'F1 Score': f1_score(y_test, predicted, average='weighted', zero_division=0),
            'ROC AUC': roc_auc_score(label_binarizer.transform(y_test), label_binarizer.transform(predicted), average='macro'),
        })
    table = pd.DataFrame(rows)
    table['Average Score'] = table[['Accuracy', 'Precision', 'Recall', 'F1 Score', 'ROC AUC']].mean(axis=1)
    log("Efficiency classifiers:\n" + table.to_string(index=False))

    best_name = table.loc[table['Average Score'].idxmax(), 'Model']
    best = models[best_name]
    best.fit(X, y)  # retrain on every row
    log(f"The most successful classifier is: {best_name}")
    return best, best_name
