"""Sparse pressure projection for the existing CFD kernel.
Identical masked staggered Laplacian and single-cell gauge; scalable AMG/CG
replaces only direct sparse LU factorization. No reduction of grid or fields.
"""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import cg
import pyamg

def pressure_matrix(ids,mask,faces,spacing):
    n=int(mask.sum())
    if n<2: raise ValueError('pressure system has fewer than two fluid cells')
    diag=np.zeros(n,dtype=np.float64)
    rr=[];cc=[];vv=[]
    idtype=np.int32 if n<=np.iinfo(np.int32).max else np.int64
    for axis,face,ds in zip((2,1,0),faces,spacing):
        a=ids[face].astype(idtype,copy=False)
        b=np.roll(ids,-1,axis=axis)[face].astype(idtype,copy=False)
        k=1./ds**2
        off=np.full(a.size,-k,dtype=np.float64)
        rr.extend((a,b));cc.extend((b,a));vv.extend((off,off))
        np.add.at(diag,a,k);np.add.at(diag,b,k)
    i=np.arange(n,dtype=idtype)
    rr.append(i);cc.append(i);vv.append(diag)
    rows=np.concatenate(rr);cols=np.concatenate(cc);vals=np.concatenate(vv)
    del rr,cc,vv,diag
    a=coo_matrix((vals,(rows,cols)),shape=(n,n)).tocsr()
    del rows,cols,vals
    return a[1:,1:].tocsr()

def build_pressure_solver(ids,mask,faces,spacing):
    a=pressure_matrix(ids,mask,faces,spacing)
    print('PRESSURE_MATRIX',a.shape[0],a.nnz,flush=True)
    # Classical algebraic multigrid for the same SPD finite-volume matrix.
    hierarchy=pyamg.ruge_stuben_solver(a)
    preconditioner=hierarchy.aspreconditioner(cycle='V')
    print('PRESSURE_AMG_READY','levels',len(hierarchy.levels),'complexity',hierarchy.operator_complexity(),flush=True)
    previous=None
    def solve(rhs):
        nonlocal previous
        rhs=np.asarray(rhs,dtype=np.float64)
        if not np.any(rhs):
            previous=np.zeros_like(rhs)
            return previous
        x,info=cg(a,rhs,x0=previous,M=preconditioner,rtol=1e-12,atol=1e-13)
        residual=float(np.max(np.abs(a@x-rhs)))
        # Independent residual check; retains the original CFD divergence checks.
        if info!=0 or not np.isfinite(residual) or residual>1e-10:
            raise RuntimeError(f'Pressure projection failed to converge: info={info}, max residual={residual}')
        previous=x
        return x
    return solve
