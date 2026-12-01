#!/usr/bin/env nextflow
nextflow.enable.dsl=2

process TrainModel {
    // MLFLOW_* / AWS_* / GITHUB_* are inherited from the launching environment (local executor)
    publishDir "${workflow.projectDir}/outputs", mode: 'copy'

    input:
    path model_input        // CSV file from feature extraction
    path train_script
    path params_file

    output:
    path 'metrics.json'
    path 'predictions.csv'
    path 'model.pkl'
    path 'mlflow_run.json'

    script:
    """
    python ${train_script} ${model_input} ${params_file} .
    """
}

workflow {
    TrainModel(
        Channel.fromPath('data/model_ready/student_depression_dataset_model_ready.csv', checkIfExists: true),
        Channel.fromPath('src/train.py', checkIfExists: true),
        Channel.fromPath('params.yaml', checkIfExists: true)
    )
}
