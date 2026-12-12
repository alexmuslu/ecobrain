# ecobrain.py
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score
from sklearn.preprocessing import LabelBinarizer
import numpy as np

def calculate_optimum_energy(debug_mode=True):
    log_messages = []
    
    def log(message):
        if debug_mode:
            print(message)
        log_messages.append(message)

    # Veri setini yükle
    df = pd.read_csv('static/progresses.csv')
    log("Loaded progresses.csv")

    # Sütun adlarını temizle
    df.columns = df.columns.str.strip()
    log("Stripped columns")

    # Eğitim ve test setini 80/20 oranında ayır
    X = df[['heater_kw', 'rising_heat', 'energy_kwh_total', 'temperature_lack', 'humidity_lack']]
    y = df['efficiency']
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    log("Split data into training and test sets")

    # Sınıflandırma algoritmalarını başlat
    models = {
        'Logistic Regression': LogisticRegression(max_iter=200),
        'Decision Tree': DecisionTreeClassifier(),
        'Random Forest': RandomForestClassifier()
    }

    # Değerlendirme metrikleri için sözlük
    results = {'Model': [], 'Accuracy': [], 'Precision': [], 'Recall': [], 'F1 Score': [], 'ROC AUC': []}

    # Her modeli eğit ve değerlendir
    for model_name, model in models.items():
        log(f"\nTraining {model_name}...")
        
        # Ensure at least two classes are present
        if len(y_train.unique()) > 1:
            model.fit(X_train, y_train)
            y_pred = model.predict(X_test)

            accuracy = accuracy_score(y_test, y_pred)
            precision = precision_score(y_test, y_pred, average='weighted', zero_division=0)
            recall = recall_score(y_test, y_pred, average='weighted', zero_division=0)
            f1 = f1_score(y_test, y_pred, average='weighted', zero_division=0)
            
            lb = LabelBinarizer()
            lb.fit(y)  # fit on all classes so test/pred shapes always match
            y_test_binarized = lb.transform(y_test)
            y_pred_binarized = lb.transform(y_pred)
            roc_auc = roc_auc_score(y_test_binarized, y_pred_binarized, average='macro')

            results['Model'].append(model_name)
            results['Accuracy'].append(accuracy)
            results['Precision'].append(precision)
            results['Recall'].append(recall)
            results['F1 Score'].append(f1)
            results['ROC AUC'].append(roc_auc)
        else:
            log(f"Not enough classes to train {model_name}")

    results_df = pd.DataFrame(results)
    if results_df.empty:
        log("Every row has the same efficiency label, so there is nothing to compare.")
        return None, log_messages, None
    log(results_df.to_string())

    # Ortalama skoru hesapla ve en başarılı modeli bul
    results_df['Average Score'] = results_df[['Accuracy', 'Precision', 'Recall', 'F1 Score', 'ROC AUC']].mean(axis=1)
    most_successful_model_name = results_df.loc[results_df['Average Score'].idxmax(), 'Model']
    log(f"\nThe most successful model is: {most_successful_model_name}\n")

    # En başarılı modeli tekrar eğit ve yeni verilerle tahmin yap
    best_model = models[most_successful_model_name]
    best_model.fit(X, y)  # Tüm veri üzerinde yeniden eğit

    # Yeni veriler için tahmin yapma fonksiyonu
    def predict_efficiency(new_data):
        predictions = best_model.predict(new_data)
        return predictions

    # Son 20-40 kaydı yeni veri olarak al
    num_records = 40  # You can change this to 40 if needed
    new_data = df.iloc[-num_records:][['heater_kw', 'rising_heat', 'energy_kwh_total', 'temperature_lack', 'humidity_lack']]

    # Yeni veriler üzerinde tahmin yap
    new_predictions = predict_efficiency(new_data)

    # Tahmin sonuçlarını verisetine ekle
    new_data['predicted_efficiency'] = new_predictions

    # Debug: print predictions
    log("\nPredictions for new data:\n" + new_data.to_string())

    # Sadece High-Efficient olan kayıtları al ve kaydet
    high_efficient_predictions = new_data[new_data['predicted_efficiency'] == "'High-Efficient'"]

    # Debug: Check if high-efficient predictions are found
    if high_efficient_predictions.empty:
        log("No high-efficient predictions found.")
        optimum_energy = None
    else:
        high_efficient_predictions.to_csv('static/predictions.csv', index=False)
        log("High-efficient predictions saved to static/predictions.csv")

    # Debug: print high-efficient predictions
    log("\nHigh-efficient predictions:\n" + high_efficient_predictions.to_string())

    # Recommended heater power: the average heater power (kW) of the most recent high-efficient hours
    if not high_efficient_predictions.empty:
        optimum_energy = high_efficient_predictions['heater_kw'].mean()
        log(f"Recommended heater power: {optimum_energy:.2f} kW")
    else:
        optimum_energy = None
        log("No high-efficient observations to calculate Optimum Energy.")

    return (format(optimum_energy, '.2f') if optimum_energy is not None else None), log_messages, most_successful_model_name

