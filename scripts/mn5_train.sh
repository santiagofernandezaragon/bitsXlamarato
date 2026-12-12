#!/bin/bash
# Slurm job for MareNostrum 5 (CPU / GPP partition).
# Submit from the project root on MN5; the first argument is the script to run, the rest go to it:
#     sbatch scripts/mn5_train.sh run_benchmark
#     sbatch --job-name=ela-dynamic scripts/mn5_train.sh run_dynamic --horizons 6 12
# Data: data/proact_processed/ by default (cleaned export); pass --data-dir to override.
#
# NOTE: the hackathon reservations are named "backwards":
#   bitsxlamarato26-acc -> CPU nodes (gpp partition)  <- used here
#   bitsxlamarato26-gpp -> GPU nodes (acc partition)
#SBATCH --job-name=ela-train
#SBATCH --account=nct_404
#SBATCH --qos=gp_training
#SBATCH --reservation=bitsxlamarato26-acc
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=112
#SBATCH --time=02:00:00
#SBATCH --output=logs/%x-%j.out
#SBATCH --error=logs/%x-%j.err

set -euo pipefail
umask 077    # results stay private: the nct_404 group is shared with other teams

module purge
module load intel impi mkl hdf5 python/3.12.1
unset PYTHONPATH   # the module points it at its own site-packages, which would shadow the venv
source .venv-mn5/bin/activate

export OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK}
export MPLBACKEND=Agg
export NUMEXPR_MAX_THREADS=${SLURM_CPUS_PER_TASK}

SCRIPT=${1:?usage: sbatch scripts/mn5_train.sh <run_benchmark|run_pipelines|run_dynamic|run_validation> [args]}
shift
echo "Script: ${SCRIPT}  Args: $*  Node: $(hostname)  CPUs: ${SLURM_CPUS_PER_TASK}  Start: $(date)"
python -u "scripts/${SCRIPT%.py}.py" "$@"
echo "End: $(date)"
