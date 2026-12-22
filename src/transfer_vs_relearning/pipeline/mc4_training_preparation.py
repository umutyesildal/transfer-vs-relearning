"""Frozen mC4 M1→general-Turkish training config construction (no execution)."""
from pathlib import Path
ROLES=('olmo','qwen','smollm')
UPDATES=(8,15,38,76,152,381,762)
TRAIN_TOKENS=49938432
VALIDATION_TOKENS=1048576

def make_config(role, *, root, parent_manifest, block_root):
    if role not in ROLES:raise ValueError('unknown model role')
    for path in (root,parent_manifest,block_root):
        if not Path(path).is_absolute():raise ValueError('absolute paths required')
    return {
      'dataset':{'version':'mc4_m1_general_v1','pretokenized':True,'text_field':'text','split_seed':42,
        'dataset_dir':str(Path(block_root)/'blocks'/role),
        'dataset_manifest':str(Path(block_root)/'manifests/output_manifest.json'),
        'train_file':str(Path(block_root)/'blocks'/role/'train.jsonl'),
        'validation_file':str(Path(block_root)/'blocks'/role/'validation.jsonl')},
      'model':{'base_model_manifest':str(parent_manifest)},
      'training':{'run_name':'m2_mc4_'+role+'_m2_a_seed42','output_root':str(Path(root)/'training'/role),
        'block_size':512,'learning_rate':1e-5,'num_train_epochs':1.0,'max_steps':762,
        'per_device_train_batch_size':4,'per_device_eval_batch_size':1,'gradient_accumulation_steps':32,
        'warmup_steps':15,'weight_decay':0.0,'adam_beta1':0.9,'adam_beta2':0.999,'adam_epsilon':1e-8,
        'lr_scheduler_type':'constant_with_warmup','loss_mode':'full_sequence','model_load_dtype':'bfloat16',
        'bf16':True,'fp16':False,'gradient_checkpointing':True,'optimizer_foreach':False,
        'max_grad_norm':1.0,'logging_steps':5,'checkpoint_updates':list(UPDATES),
        'in_training_eval_updates':list(UPDATES),'save_total_limit':len(UPDATES),'seed':42,'data_seed':42},
      'runtime':{'local_files_only':True,'world_size':1},
      'metadata':{'role':role,'arm':'M2-A','parent':'M1_epoch_036','synthetic_reexposure':False,
        'effective_native_tokens_per_update':65536,'primary_endpoint_update':762,
        'warmup_updates':[8,15],'corpus_and_preprocessing_contrast_not_isolated_corpus_causal_effect':True}}

def validate_config(cfg):
    t=cfg['training'];role=cfg['metadata']['role']
    expected=make_config(role,root=str(Path(t['output_root']).parent.parent),
      parent_manifest=cfg['model']['base_model_manifest'],
      block_root=str(Path(cfg['dataset']['dataset_manifest']).parent.parent))
    if cfg!=expected:raise ValueError('frozen mC4 recipe/config drift')
    if t['max_steps']*t['per_device_train_batch_size']*t['gradient_accumulation_steps']*t['block_size']!=TRAIN_TOKENS:
        raise ValueError('exact effective token budget drift')
